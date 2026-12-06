import asyncio
import contextlib
import signal
import sys
from types import FrameType

from tlon_foundation.events.event import Event, EventType
from tlon_foundation.logger import configure_logging, get_logger
from tlon_foundation.metrics import init_metrics, shutdown_metrics
from tlon_foundation.paths import TlonPaths
from tlon_foundation.settings import Settings, load_process_env
from tlon_foundation.tracing.otel import init_tracing, shutdown_tracing
from tlon_server.api.rest import WEBUI_DIST_DIR, RESTServer
from tlon_server.application.model_setup import ModelSetupFacade
from tlon_server.bootstrap import Runtime, build_runtime
from tlon_server.core.client_gateway import ClientGateway
from tlon_server.core.local_identity import LocalIdentity
from tlon_server.core.member_directory import MemberDirectory
from tlon_server.core.notification_service import NotificationService
from tlon_server.core.session_manager import SessionManager
from tlon_server.gitea_webhook import GiteaWebhookServer

logger = get_logger(__name__)

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _startup_banner(host: str, rest_port: int) -> str:
    authority = f"[{host}]" if ":" in host else host
    base = f"http://{authority}:{rest_port}"
    lines = [
        "",
        "🐙 Tlon dream is running",
        f"   REST + SSE : {base}",
    ]
    if (WEBUI_DIST_DIR / "index.html").is_file():
        lines.append(f"   WebUI      : {base}/ui/")
    else:
        lines.append("   WebUI      : not built (cd apps/webui && npm install && npm run build)")
    lines.append("")
    return "\n".join(lines)


class ServerApp:

    def __init__(
        self,
        host: str = "127.0.0.1",
        rest_port: int = 8080,
        tlon_paths: TlonPaths | None = None,
        settings: Settings | None = None,
    ):
        if host not in _LOOPBACK_HOSTS:
            raise ValueError("Tlon only supports loopback hosts: 127.0.0.1, localhost, ::1")
        self.host = host
        self.rest_port = rest_port
        self._paths = tlon_paths or TlonPaths()
        self._settings = settings or Settings.from_env()
        self.shared_dir = self._paths.shared_dir()

        self._runtime: Runtime | None = None

        self.client_gateway: ClientGateway | None = None
        self.rest: RESTServer | None = None

        self._shutdown_event = asyncio.Event()
        self.ready = asyncio.Event()
        self._running = False
        self._gitea_start_task: asyncio.Task[None] | None = None
        self._gitea_webhook: GiteaWebhookServer | None = None
        self._shutdown_started = False

    async def initialize(self) -> None:
        logger.info("server_initializing")

        identity = LocalIdentity(self._paths.webui_identity_file())

        init_tracing(
            self._paths.traces_dir(),
            otlp_endpoint=self._settings.otel_exporter_otlp_endpoint,
        )
        init_metrics()

        runtime = await build_runtime(self._paths, self._settings)
        self._runtime = runtime

        agent_ids = set(runtime.members.list_ids())
        agent_ids.update(config.id for config in runtime.configs.list_agent_configs())
        if identity.username is not None and any(
            agent_id.casefold() == identity.username.casefold() for agent_id in agent_ids
        ):
            await self.shutdown()
            raise ValueError(
                f"WebUI identity '{identity.username}' conflicts with an agent address; "
                "remove or rename the conflicting agent before starting Tlon"
            )

        session_manager = SessionManager()
        logger.info("component_initialized", component="session_manager")

        notification_service = NotificationService(
            events=runtime.events,
            session_manager=session_manager,
        )
        logger.info("component_initialized", component="notification_service")

        member_directory = MemberDirectory(
            members=runtime.members,
            events=runtime.events,
        )
        logger.info("component_initialized", component="member_directory")

        self.client_gateway = ClientGateway(
            session_manager=session_manager,
            notification_service=notification_service,
            member_directory=member_directory,
            data_dir=self.shared_dir,
            host=self.host,
            port=self.rest_port,
        )
        await self.client_gateway.initialize()
        logger.info("component_initialized", component="client_gateway")

        self.rest = RESTServer(
            self.client_gateway,
            members=runtime.members,
            mail=runtime.mail,
            prototypes=runtime.prototypes,
            observability=runtime.observability,
            configs=runtime.configs,
            events=runtime.events,
            arena=runtime.arena,
            gitea=runtime.gitea,
            model_setup=ModelSetupFacade(self._paths, runtime.configs, runtime.members),
            host=self.host,
            port=self.rest_port,
            identity=identity,
            github_webhook_secret=self._settings.github_webhook_secret or None,
        )

        self._running = False
        agent_count = len(runtime.members.list_ids())
        await runtime.event_bus.publish(
            Event(
                type=EventType.SYSTEM_STARTUP,
                payload={"agents": agent_count},
                source="server",
            )
        )
        logger.info(
            "server_initialized",
            agent_count=agent_count,
            url=f"http://{self.host}:{self.rest_port}",
        )


    async def start(self) -> None:
        if self._running:
            logger.warning("server_already_running")
            return

        self._running = True

        assert self.rest is not None
        await self.rest.start()
        self.rest_port = self.rest.port
        assert self.client_gateway is not None
        self.client_gateway.port = self.rest_port
        self._gitea_start_task = asyncio.create_task(self._start_gitea())
        self.ready.set()

        agent_count = len(self._runtime.members.list_ids()) if self._runtime else 0
        logger.info(
            "server_started",
            host=self.host,
            rest_port=self.rest_port,
            agent_count=agent_count,
        )
        print(_startup_banner(self.host, self.rest_port), flush=True)
        print(
            f"   Gitea      : starting — http://127.0.0.1:{self._settings.gitea_port}/",
            flush=True,
        )

        await self._shutdown_event.wait()

        logger.info("shutdown_signal_received")

    async def _start_gitea(self) -> None:
        assert self._runtime is not None
        status = await self._runtime.gitea.ensure_started()
        logger.info("gitea_status", **status)
        print(
            f"   Gitea      : {status['state']} — {status['url']} ({status['message']})",
            flush=True,
        )
        if status["state"] != "ready":
            return
        coordinator = self._runtime.gitea.webhooks
        if coordinator is None:
            return
        listener = GiteaWebhookServer(coordinator, self._settings.gitea_webhook_port)
        self._gitea_webhook = listener
        try:
            await listener.start()
            await coordinator.start(listener.port)
        except asyncio.CancelledError:
            await listener.stop()
            raise
        except Exception:
            await listener.stop()
            coordinator.unavailable("Gitea notification listener could not start")
            logger.warning("gitea_webhook_unavailable")

    async def shutdown(self) -> None:
        if self._shutdown_started:
            return
        self._shutdown_started = True

        if not self._running and self._runtime is None:
            return

        runtime = self._runtime
        if runtime:
            await runtime.event_bus.publish(
                Event(
                    type=EventType.SYSTEM_SHUTDOWN,
                    payload={},
                    source="server",
                )
            )

        logger.info("server_stopping")

        if self.rest:
            await self.rest.stop()

        if self.client_gateway:
            await self.client_gateway.shutdown()

        if self._gitea_start_task is not None:
            self._gitea_start_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._gitea_start_task

        if self._gitea_webhook is not None:
            await self._gitea_webhook.stop()

        if runtime:
            await runtime.shutdown()

        shutdown_tracing()
        shutdown_metrics()

        self._running = False
        self._shutdown_event.set()

        logger.info("server_stopped")


async def run_server(
    host: str = "127.0.0.1",
    rest_port: int = 8080,
    log_level: str = "INFO",
    debug: bool = False,
    tlon_paths: TlonPaths | None = None,
    settings: Settings | None = None,
) -> int:
    tlon_paths = tlon_paths or TlonPaths()
    if settings is None:
        load_process_env(tlon_paths)
        settings = Settings.from_env()
    configure_logging(
        log_level=log_level,
        debug=debug,
        log_dir=tlon_paths.logs_dir(),
        retention_days=settings.log_retention_days,
    )

    logger.info("server_starting", host=host, rest_port=rest_port)

    app = ServerApp(host=host, rest_port=rest_port, tlon_paths=tlon_paths, settings=settings)

    loop = asyncio.get_running_loop()
    task = asyncio.current_task()
    assert task is not None
    requested_stop = False
    cleaning_up = False
    if sys.platform == "win32":
        stop_signal = signal.SIGBREAK
    else:
        stop_signal = signal.SIGTERM
    previous_handler = signal.getsignal(stop_signal)
    installed = False

    def request_stop() -> None:
        nonlocal requested_stop
        if requested_stop or cleaning_up:
            return
        requested_stop = True
        logger.info("signal_received", signal=stop_signal.name)
        task.cancel()

    def console_stop(signum: int, frame: FrameType | None) -> None:
        loop.call_soon_threadsafe(request_stop)

    try:
        if sys.platform == "win32":
            signal.signal(stop_signal, console_stop)
        else:
            loop.add_signal_handler(stop_signal, request_stop)
        installed = True
        await app.initialize()
        await app.start()
        return 0
    except asyncio.CancelledError:
        if not requested_stop:
            raise
        return 0
    except Exception as e:
        logger.error("server_error", error=str(e), exc_info=True)
        return 1
    finally:
        cleaning_up = True
        try:
            await app.shutdown()
        finally:
            if installed:
                if sys.platform != "win32":
                    loop.remove_signal_handler(stop_signal)
                signal.signal(stop_signal, previous_handler)
