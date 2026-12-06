import asyncio
import time
from collections.abc import Awaitable, Callable, Coroutine
from contextlib import suppress
from datetime import UTC, datetime
from functools import partial
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from tlon_foundation.component import Component
from tlon_foundation.events.event import Event, EventType
from tlon_foundation.events.event_bus import EventBus
from tlon_foundation.execution import bind_execution
from tlon_foundation.logger import get_logger
from tlon_foundation.paths import TlonPaths
from tlon_foundation.tracing.trace_context import continue_trace, start_span
from tlon_mail.post_office import PostOffice
from tlon_mail.resolver import MemberAddress
from tlon_mail.store import MailStore
from tlon_members.config import AgentConfig
from tlon_members.cron import CronScheduler
from tlon_members.frozen_work import has_frozen_work
from tlon_members.health import PublicHealthMonitor
from tlon_members.lifecycle import StartRequest, StopRequest
from tlon_members.lifecycle_service.ports import StopRejectedError
from tlon_members.loader import load_member_spec, read_member_spec
from tlon_members.program_package import compile_program
from tlon_members.reaper import IdleReaper
from tlon_members.runtime import MemberRuntime
from tlon_members.scheduling_store import SchedulingStore
from tlon_members.spawn import SpawnManager
from tlon_prototypes.member_spec import MemberSpec
from tlosure.builtins import Builtin

if TYPE_CHECKING:
    from tlon_members.config import AgentInfoProvider

logger = get_logger(__name__)


class AgentRegistry(Component):

    _START_TIMEOUT_SECONDS = 60.0

    _PENDING_STOP_POLL_SECONDS = 1.0

    def __init__(
        self,
        event_bus: EventBus,
        agent_info_provider: "AgentInfoProvider",
        tlon_paths: "TlonPaths",
        max_activations: int = 8,
        max_spawn_depth: int = 3,
        run_spawn_quota: int = 2,
        *,
        activate: Callable[["AgentRegistry", AgentConfig, MemberSpec], Awaitable[MemberRuntime]],
        start_grace: Callable[[AgentConfig], float],
        host_builtins: dict[str, Builtin],
        post_office: PostOffice | None = None,
    ) -> None:
        super().__init__(name="AgentRegistry")
        self.event_bus = event_bus
        self._agent_info = agent_info_provider
        self._paths = tlon_paths
        self._scheduling_store = SchedulingStore(tlon_paths.mail_database_file())
        self._scheduling_intents: dict[str, tuple[str, str | None, str]] = {}
        self._sleep_tasks: dict[str, asyncio.Task[None]] = {}
        self._dead: set[str] = set()
        self._terminating: set[str] = set()
        self._post_office = post_office
        self._activate = activate
        self._start_grace = start_grace
        self._mail_rescue_task: asyncio.Task[None] | None = None
        self._mail_rescue_not_before: dict[str, float] = {}
        self._lifecycle_tasks: set[asyncio.Task[None]] = set()
        self._shutting_down = False

        self._spawn = SpawnManager(
            tlon_paths,
            partial(compile_program, builtins=host_builtins),
            agent_info_provider.reload_agent,
            max_activations,
            max_spawn_depth,
            run_spawn_quota,
        )
        self._reaper = IdleReaper(self._idle_members, event_bus)
        self._health = PublicHealthMonitor(
            event_bus=event_bus,
            agent_info_provider=agent_info_provider,
            tlon_paths=tlon_paths,
        )
        self._cron = CronScheduler(
            post_office=post_office,
            event_bus=event_bus,
            agent_info_provider=agent_info_provider,
            tlon_paths=tlon_paths,
        )

        self._registered_ids: list[str] = []

        self._agents: dict[str, MemberRuntime] = {}


        self._waking: set[str] = set()
        self._wake_locks: dict[str, asyncio.Lock] = {}

        self._pending_stops: dict[str, str] = {}
        self._pending_stop_tasks: dict[str, asyncio.Task[None]] = {}

        self._request_subscriptions: list[str] = []
        self._idle_monitor_task: asyncio.Task[None] | None = None

        self._profiles: dict[str, MemberSpec | None] = {}

        self._host_builtins = host_builtins

        logger.info("agent_registry_constructed")

    def _member_builtins(self) -> dict[str, Builtin]:
        return dict(self._host_builtins)

    def register(self, agent_id: str) -> None:
        if not self._agent_info.get_config(agent_id):
            raise ValueError(f"Cannot register unknown agent: {agent_id}")

        if agent_id not in self._registered_ids:
            self._registered_ids.append(agent_id)
            logger.info("agent_registered", agent_id=agent_id)

    def register_all(self, agent_ids: list[str]) -> None:
        for agent_id in agent_ids:
            self.register(agent_id)


    def _load_activation_spec(self, agent_id: str, builtins: dict[str, Builtin]) -> MemberSpec:
        if has_frozen_work(agent_id, self._paths):
            return read_member_spec(agent_id, tlon_paths=self._paths)
        return load_member_spec(agent_id, tlon_paths=self._paths, builtins=builtins)

    def _spec_profile(self, agent_id: str) -> MemberSpec | None:
        cached = self._profiles.get(agent_id)
        if cached is not None:
            return cached
        if agent_id in self._profiles:
            return None
        try:
            spec = self._load_activation_spec(agent_id, self._member_builtins())
        except (FileNotFoundError, ValueError, OSError) as e:
            logger.warning("member_spec_unreadable", agent_id=agent_id, error=str(e))
            self._profiles[agent_id] = None
            return None
        self._profiles[agent_id] = spec
        return spec

    def boot_candidates(self) -> list[str]:
        candidates: list[str] = []
        for agent_id in self._registered_ids:
            spec = self._spec_profile(agent_id)
            if spec is None or not any(handler.on is None for handler in spec.handlers):
                continue
            if self._agents.get(agent_id) is not None:
                continue
            candidates.append(agent_id)
        return candidates

    def is_lazy(self, agent_id: str) -> bool:
        spec = self._spec_profile(agent_id)
        if spec is None:
            return True
        return not any(handler.on is None for handler in spec.handlers)

    async def initialize(self) -> None:
        self._shutting_down = False
        self._scheduling_intents = await asyncio.to_thread(self._scheduling_store.load)
        for member_id, (action, wake_at, origin) in list(self._scheduling_intents.items()):
            if action == "exit":
                await asyncio.to_thread(
                    MailStore(self._paths.mail_database_file()).retire, member_id
                )
                self._dead.add(member_id)
                await asyncio.to_thread(self._scheduling_store.delete, member_id)
                self._scheduling_intents.pop(member_id, None)
            elif action == "wait" or origin.startswith("admin:pending:"):
                await asyncio.to_thread(self._scheduling_store.delete, member_id)
                self._scheduling_intents.pop(member_id, None)
            elif wake_at is not None:
                self._schedule_deadline(member_id, wake_at)
        logger.info("agent_registry_initializing", agent_ids=self._registered_ids)

        if not self._request_subscriptions:
            self._request_subscriptions.append(
                self.event_bus.subscribe(EventType.AGENT_START_REQUEST, self._on_start_request)
            )
            self._request_subscriptions.append(
                self.event_bus.subscribe(EventType.AGENT_STOP_REQUEST, self._on_stop_request)
            )
            self._request_subscriptions.append(
                self.event_bus.subscribe(EventType.MAIL_DELIVERED, self._on_mail_delivered)
            )

        if self._idle_monitor_task is None:
            with bind_execution(None):
                self._idle_monitor_task = asyncio.create_task(self._reaper.run())

        if self._mail_rescue_task is None:
            with bind_execution(None):
                self._mail_rescue_task = asyncio.create_task(self._rescue_mail_loop())

        await self._health.initialize()

        await self._cron.initialize()

        self._initialized = True
        logger.info(
            "agent_registry_initialized",
            active_count=len(self._agents),
            registered_ids=self._registered_ids,
        )

    async def shutdown(self) -> None:
        self._shutting_down = True
        sleepers = list(self._sleep_tasks.values())
        for task in sleepers:
            task.cancel()
        if sleepers:
            await asyncio.gather(*sleepers, return_exceptions=True)
        self._sleep_tasks.clear()
        logger.info("agent_registry_shutdown_started")

        if self._mail_rescue_task is not None:
            self._mail_rescue_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._mail_rescue_task
            self._mail_rescue_task = None

        if self._idle_monitor_task:
            self._idle_monitor_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._idle_monitor_task
            self._idle_monitor_task = None

        tasks = list(self._lifecycle_tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._lifecycle_tasks.clear()
        self._mail_rescue_not_before.clear()

        await self._health.shutdown()

        await self._cron.shutdown()

        for task in list(self._pending_stop_tasks.values()):
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        self._pending_stop_tasks.clear()
        self._pending_stops.clear()

        for subscription in self._request_subscriptions:
            self.event_bus.unsubscribe(subscription)
        self._request_subscriptions.clear()

        async def stop_agent(agent_id: str, agent: MemberRuntime) -> None:
            try:
                await agent.shutdown()
                logger.info("agent_shutdown", agent_id=agent_id)
            except Exception as e:
                logger.error("agent_shutdown_failed", agent_id=agent_id, error=str(e))

        await asyncio.gather(
            *(stop_agent(agent_id, agent) for agent_id, agent in self._agents.items())
        )

        self._agents.clear()
        self._registered_ids.clear()
        self._waking.clear()
        self._spawn.reset()
        self._profiles.clear()
        self._initialized = False

        logger.info("agent_registry_shutdown_completed")

    async def _start_agent(self, agent_id: str) -> MemberRuntime | None:
        if not self.can_schedule(agent_id):
            return None
        if await asyncio.to_thread(
            MailStore(self._paths.mail_database_file()).is_retired, agent_id
        ):
            logger.warning("retired_member_start_rejected", agent_id=agent_id)
            return None
        if agent_id in self._agents:
            return self._agents[agent_id]

        config = self._agent_info.get_config(agent_id)
        if not config:
            logger.error("unknown_agent", agent_id=agent_id)
            return None

        member: MemberRuntime | None = None
        try:
            logger.info("agent_starting", agent_id=agent_id, agent_name=config.name)

            builtins = self._member_builtins()
            spec = self._load_activation_spec(agent_id, builtins)
            self._profiles[agent_id] = spec
            member = await self._activate(self, config, spec)
            await member.initialize()

            self._agents[agent_id] = member

            await self.event_bus.publish(
                Event(
                    type=EventType.AGENT_STARTED,
                    payload={
                        "agent_id": agent_id,
                        "name": config.name,
                        "spec_hash": spec.source_hash,
                    },
                    source="agent_registry",
                )
            )

            logger.info(
                "agent_started",
                agent_id=agent_id,
                agent_name=config.name,
                spec_hash=spec.source_hash,
            )
            return member

        except asyncio.CancelledError:
            if member is not None:
                await member.shutdown()
            raise
        except Exception as e:
            logger.error("agent_start_failed", agent_id=agent_id, error=str(e), exc_info=True)
            return None


    async def _rescue_mail_loop(self) -> None:
        while True:
            try:
                await self._rescue_sleeping_mail()
            except Exception:
                logger.exception("mail_rescue_failed")
            await asyncio.sleep(30)

    async def _rescue_sleeping_mail(self) -> None:
        store = MailStore(self._paths.mail_database_file())
        for member_id in await asyncio.to_thread(store.unread_member_ids):
            if time.monotonic() < self._mail_rescue_not_before.get(member_id, 0):
                continue
            await self._on_mail_delivered(
                Event(
                    type=EventType.MAIL_DELIVERED,
                    payload={"recipient": member_id},
                    source="mail_rescue",
                )
            )

    def defer_mail_rescue(self, agent_id: str) -> None:
        config = self._agent_info.get_config(agent_id)
        if config is not None:
            self._mail_rescue_not_before[agent_id] = (
                time.monotonic() + config.mail_rescan_interval_seconds
            )

    async def _on_mail_delivered(self, event: Event) -> None:
        recipient = event.payload.get("recipient")
        if not isinstance(recipient, str):
            return
        if not self.can_schedule(recipient):
            return
        if await asyncio.to_thread(
            MailStore(self._paths.mail_database_file()).is_retired, recipient
        ):
            return
        if self._agents.get(recipient) is not None or recipient in self._waking:
            return
        if self._agent_info.get_config(recipient) is None:
            return
        spec = self._spec_profile(recipient)
        if spec is None or not any(
            handler.on is EventType.MAIL_DELIVERED for handler in spec.handlers
        ):
            return
        await self.event_bus.publish(
            Event(
                type=EventType.AGENT_START_REQUEST,
                payload=StartRequest(agent_id=recipient, reason="wake"),
                source="agent_registry",
                trace_id=event.trace_id,
                span_id=event.span_id,
                parent_span_id=event.parent_span_id,
            )
        )

    def _launch_lifecycle(self, coroutine: Coroutine[object, object, Any]) -> None:
        with bind_execution(None):
            task = asyncio.create_task(coroutine)
            task.add_done_callback(self._lifecycle_done)
        self._lifecycle_tasks.add(task)

    def _lifecycle_done(self, task: asyncio.Task[None]) -> None:
        self._lifecycle_tasks.discard(task)
        if not task.cancelled() and (error := task.exception()) is not None:
            logger.error("lifecycle_task_failed", error=str(error))

    async def _on_start_request(self, event: Event) -> None:
        if self._shutting_down:
            return
        request = event.payload
        if not isinstance(request, StartRequest):
            return

        agent_id = request.agent_id
        if agent_id in self._agents or agent_id in self._waking:
            return
        if not self._agent_info.get_config(agent_id):
            return
        self._waking.add(agent_id)
        self._launch_lifecycle(self._fulfill_start_request(request, event))

    async def _fulfill_start_request(self, request: StartRequest, event: Event) -> None:
        agent_id = request.agent_id
        lock = self._wake_locks.setdefault(agent_id, asyncio.Lock())
        try:
            async with lock:
                if request.reason == "wake":
                    await self._fulfill_wake(agent_id, event)
                else:
                    await self._fulfill_boot(agent_id, request.reason)
        finally:
            self._waking.discard(agent_id)

    async def _start_agent_guarded(self, agent_id: str) -> MemberRuntime | None:
        config = self._agent_info.get_config(agent_id)
        timeout = self._START_TIMEOUT_SECONDS
        if config is not None:
            timeout += self._start_grace(config)
        try:
            return await asyncio.wait_for(self._start_agent(agent_id), timeout=timeout)
        except TimeoutError:
            logger.error(
                "agent_start_timeout",
                agent_id=agent_id,
                timeout_seconds=timeout,
            )
            return None

    async def _fulfill_boot(self, agent_id: str, reason: str) -> None:
        started_at = time.monotonic()
        logger.info("agent_starting", agent_id=agent_id, reason=reason)
        agent = await self._start_agent_guarded(agent_id)
        if agent is None:
            logger.error("agent_start_failed", agent_id=agent_id, reason=reason)
            return
        logger.info(
            "agent_started",
            agent_id=agent_id,
            reason=reason,
            start_duration_seconds=round(time.monotonic() - started_at, 3),
        )

    async def _fulfill_wake(self, agent_id: str, request_event: Event) -> None:
        started_at = time.monotonic()
        logger.info("agent_waking", agent_id=agent_id)
        await self.event_bus.publish(
            Event(
                type=EventType.AGENT_WAKING,
                payload={"agent_id": agent_id},
                source="agent_registry",
                trace_id=request_event.trace_id,
                span_id=request_event.span_id,
                parent_span_id=request_event.parent_span_id,
            )
        )

        if request_event.trace_id:
            with (
                continue_trace(request_event.trace_id, request_event.span_id),
                start_span(
                    "agent.wake",
                    source="agent_registry",
                    attributes={"agent_id": agent_id},
                ),
            ):
                agent = await self._start_agent_guarded(agent_id)
        else:
            with start_span(
                "agent.wake",
                source="agent_registry",
                attributes={"agent_id": agent_id},
            ):
                agent = await self._start_agent_guarded(agent_id)

        wake_duration = time.monotonic() - started_at

        if agent is None:
            logger.error("agent_wake_failed", agent_id=agent_id)
            await self.event_bus.publish(
                Event(
                    type=EventType.AGENT_WAKE_FAILED,
                    payload={"agent_id": agent_id},
                    source="agent_registry",
                    trace_id=request_event.trace_id,
                    span_id=request_event.span_id,
                    parent_span_id=request_event.parent_span_id,
                )
            )
            return

        logger.info(
            "agent_woken",
            agent_id=agent_id,
            wake_duration_seconds=round(wake_duration, 3),
        )
        await self.event_bus.publish(
            Event(
                type=EventType.AGENT_WOKEN,
                payload={
                    "agent_id": agent_id,
                    "wake_duration_seconds": round(wake_duration, 3),
                },
                source="agent_registry",
                trace_id=request_event.trace_id,
                span_id=request_event.span_id,
                parent_span_id=request_event.parent_span_id,
            )
        )

    async def _on_stop_request(self, event: Event) -> None:
        request = event.payload
        if not isinstance(request, StopRequest):
            return
        if not self._shutting_down:
            self._launch_lifecycle(self._drain_agent(request.agent_id, request.reason))


    async def adopt_agent(self, agent_id: str) -> str:
        if agent_id in self._agents or agent_id in self._registered_ids:
            await self._agent_info.reload_agent(agent_id)
            self._profiles.pop(agent_id, None)
            result = "already-known"
        elif not await self._agent_info.reload_agent(agent_id):
            result = "config-not-found"
        else:
            self.register(agent_id)
            self._profiles.pop(agent_id, None)
            config = self._agent_info.get_config(agent_id)
            if config is not None and self.is_lazy(agent_id):
                result = "registered-lazy"
            else:
                agent = await self._start_agent(agent_id)
                result = "started" if agent is not None else "start-failed"

        logger.info("agent_adopted", agent_id=agent_id, result=result)
        return result

    async def spawn_member(
        self,
        prototype: str,
        name: str,
        spawner_id: str,
        run_id: str,
        params: dict[str, Any] | None = None,
    ) -> AgentConfig:
        config = await self._spawn.create_member(
            prototype, name, spawner_id, run_id, params,
            running_count=len(self._agents),
            known_ids=self.get_all_ids(),
            spawner_config=self._agent_info.get_config(spawner_id),
        )
        agent_id = config.id
        self.register(agent_id)
        agent = await self._start_agent(agent_id)

        logger.info(
            "agent_spawned",
            agent_id=agent_id,
            agent_name=name,
            prototype=prototype,
            spawner_id=spawner_id,
            spawn_depth=config.spawn_depth,
            started=agent is not None,
        )
        await self.event_bus.publish(
            Event(
                type=EventType.AGENT_SPAWNED,
                payload={
                    "agent_id": agent_id,
                    "name": name,
                    "prototype": prototype,
                    "spawner_id": spawner_id,
                    "spawn_depth": config.spawn_depth,
                    "started": agent is not None,
                },
                source="agent_registry",
            )
        )
        return config

    async def stop_member(self, agent_id: str, stopped_by: str, when_idle: bool = False) -> bool:
        config = self._agent_info.get_config(agent_id)
        if config is None:
            raise StopRejectedError("unknown_agent", f"agent '{agent_id}' not found")

        lock = self._wake_locks.setdefault(agent_id, asyncio.Lock())
        async with lock:
            self._terminating.add(agent_id)
            try:
                retired = await asyncio.to_thread(
                    MailStore(self._paths.mail_database_file()).is_retired, agent_id
                )
                agent = self._agents.get(agent_id)
                if not retired and agent is not None and agent.is_busy:
                    if when_idle:
                        self._register_pending_stop(agent_id, stopped_by)
                        return False
                    raise StopRejectedError(
                        "active_work",
                        f"agent '{agent_id}' has active work; "
                        "wait for it to finish (drain), or stop with when_idle=true",
                    )
                if not retired:
                    await asyncio.to_thread(
                        MailStore(self._paths.mail_database_file()).retire, agent_id
                    )
                self._dead.add(agent_id)
                await asyncio.to_thread(self._scheduling_store.delete, agent_id)
                self._scheduling_intents.pop(agent_id, None)
                timer = self._sleep_tasks.pop(agent_id, None)
                if timer is not None:
                    timer.cancel()
                if agent is not None:
                    await agent.shutdown()
                    self._agents.pop(agent_id, None)
                if not retired or agent is not None:
                    await self.event_bus.publish(
                        Event(
                            type=EventType.AGENT_STOPPED,
                            payload={"agent_id": agent_id, "stopped_by": stopped_by},
                            source="agent_registry",
                        )
                    )
            finally:
                self._terminating.discard(agent_id)

        self._pending_stops.pop(agent_id, None)
        watcher = self._pending_stop_tasks.pop(agent_id, None)
        if watcher is not None and watcher is not asyncio.current_task():
            watcher.cancel()
            with suppress(asyncio.CancelledError):
                await watcher

        await self.publish_scheduling_state(agent_id)
        logger.info("agent_stopped", agent_id=agent_id, stopped_by=stopped_by)
        return True

    def _register_pending_stop(self, agent_id: str, stopped_by: str) -> None:
        self._pending_stops[agent_id] = stopped_by
        if agent_id in self._pending_stop_tasks:
            return
        logger.info("pending_stop_registered", agent_id=agent_id, stopped_by=stopped_by)
        with bind_execution(None):
            self._pending_stop_tasks[agent_id] = asyncio.create_task(
                self._watch_pending_stop(agent_id)
            )

    async def _watch_pending_stop(self, agent_id: str) -> None:
        try:
            while True:
                await asyncio.sleep(self._PENDING_STOP_POLL_SECONDS)
                stopped_by = self._pending_stops.get(agent_id)
                if stopped_by is None:
                    return
                agent = self._agents.get(agent_id)
                if agent is None:
                    await self.stop_member(agent_id, stopped_by)
                    return
                if agent.is_busy:
                    continue
                try:
                    stopped_now = await self.stop_member(
                        agent_id, stopped_by=stopped_by, when_idle=True
                    )
                except StopRejectedError as e:
                    logger.warning("pending_stop_dropped", agent_id=agent_id, reason=e.reason)
                    return
                if stopped_now:
                    logger.info("pending_stop_fired", agent_id=agent_id)
                    return
        finally:
            self._pending_stop_tasks.pop(agent_id, None)

    async def remove_member(self, agent_id: str, removed_by: str) -> bool:
        config = self._agent_info.get_config(agent_id)
        if config is None:
            raise StopRejectedError("unknown_agent", f"agent '{agent_id}' not found")

        lock = self._wake_locks.setdefault(agent_id, asyncio.Lock())
        async with lock:
            agent = self._agents.pop(agent_id, None)
            if agent is not None:
                if agent.is_busy:
                    self._agents[agent_id] = agent
                    raise StopRejectedError(
                        "active_work",
                        f"agent '{agent_id}' has live work; stop it first",
                    )
                try:
                    await agent.shutdown()
                except asyncio.CancelledError:
                    self._agents[agent_id] = agent
                    raise
                except Exception as e:
                    logger.error("agent_stop_failed", agent_id=agent_id, error=str(e))

            await asyncio.to_thread(MailStore(self._paths.mail_database_file()).retire, agent_id)
            if agent_id in self._registered_ids:
                self._registered_ids.remove(agent_id)
            self._profiles.pop(agent_id, None)
            self._mail_rescue_not_before.pop(agent_id, None)
            self._wake_locks.pop(agent_id, None)
            try:
                self._agent_info.delete_agent(agent_id)
            except ValueError:
                logger.warning("agent_home_missing", agent_id=agent_id)

        logger.info("agent_removed", agent_id=agent_id, removed_by=removed_by)
        await self.event_bus.publish(
            Event(
                type=EventType.AGENT_STOPPED,
                payload={
                    "agent_id": agent_id,
                    "stopped_by": removed_by,
                    "removed": True,
                },
                source="agent_registry",
            )
        )
        return True


    def _idle_agent(self, agent_id: str) -> MemberRuntime | None:
        config = self._agent_info.get_config(agent_id)
        agent = self._agents.get(agent_id)
        if config is None or agent is None or not self.is_lazy(agent_id):
            return None
        if agent.is_busy or agent.idle_seconds < config.idle_timeout_seconds:
            return None
        return agent

    def _idle_members(self) -> list[tuple[str, int]]:
        idle_members: list[tuple[str, int]] = []
        for agent_id in self._agents:
            try:
                agent = self._idle_agent(agent_id)
                if agent is not None:
                    idle_members.append((agent_id, int(agent.idle_seconds)))
            except Exception as e:
                logger.error("agent_idle_check_failed", agent_id=agent_id, error=str(e))
        return idle_members

    async def _drain_agent(self, agent_id: str, reason: str) -> None:
        if agent_id not in self._agents:
            return
        lock = self._wake_locks.setdefault(agent_id, asyncio.Lock())
        async with lock:
            agent = self._idle_agent(agent_id)
            if agent is None:
                return

            self._agents.pop(agent_id)
            self.defer_mail_rescue(agent_id)
            idle = int(agent.idle_seconds)
            try:
                await agent.shutdown()
            except asyncio.CancelledError:
                self._agents[agent_id] = agent
                raise
            except Exception as e:
                logger.error("agent_sleep_failed", agent_id=agent_id, error=str(e))
                return

            logger.info("agent_waiting", agent_id=agent_id, idle_seconds=idle, reason=reason)
            await self.event_bus.publish(
                Event(
                    type=EventType.AGENT_WAITING,
                    payload={"agent_id": agent_id, "state": "waiting"},
                    source="agent_registry",
                )
            )

    def get_agent(self, agent_id: str) -> MemberRuntime | None:
        return self._agents.get(agent_id)

    def get_all_agents(self) -> list[MemberRuntime]:
        return list(self._agents.values())

    def list_members(self) -> list[MemberAddress]:
        if self._post_office is None:
            raise RuntimeError("member directory requires a post office")
        return self._post_office.list_members()

    def get_all_ids(self) -> list[str]:
        return list(self._agent_info.get_all_ids())

    def get_config(self, agent_id: str) -> AgentConfig | None:
        return self._agent_info.get_config(agent_id)

    async def publish_scheduling_state(self, member_id: str) -> None:
        status = await self.get_agent_status(member_id)
        if status is not None:
            await self.event_bus.publish(
                Event(
                    type=EventType.AGENT_STATE_CHANGED,
                    payload={"agent_id": member_id, **status},
                    source="agent_registry",
                )
            )

    def can_schedule(self, member_id: str) -> bool:
        return (
            member_id not in self._dead
            and member_id not in self._terminating
            and member_id not in self._pending_stops
            and member_id not in self._scheduling_intents
            and not self._shutting_down
        )

    async def _require_live_member(self, member_id: str) -> None:
        if self._agent_info.get_config(member_id) is None:
            raise StopRejectedError("unknown_agent", f"agent '{member_id}' not found")
        intent = self._scheduling_intents.get(member_id)
        retired = await asyncio.to_thread(
            MailStore(self._paths.mail_database_file()).is_retired, member_id
        )
        if (
            retired
            or member_id in self._dead
            or member_id in self._pending_stops
            or member_id in self._terminating
            or (intent is not None and intent[0] == "exit")
        ):
            raise StopRejectedError("state_conflict", "member is dead or permanently exiting")

    async def wake_member(self, member_id: str) -> bool:
        lock = self._wake_locks.setdefault(member_id, asyncio.Lock())
        async with lock:
            await self._require_live_member(member_id)
            intent = self._scheduling_intents.get(member_id)
            agent = self._agents.get(member_id)
            if intent is None or intent[0] != "sleep" or (agent is not None and agent.is_busy):
                raise StopRejectedError("state_conflict", "member is not sleeping")
            await asyncio.to_thread(self._scheduling_store.delete, member_id)
            self._scheduling_intents.pop(member_id, None)
            timer = self._sleep_tasks.pop(member_id, None)
            if timer is not None:
                timer.cancel()
        await self.publish_scheduling_state(member_id)
        await self._resume_unread_mail(member_id, "admin_wake")
        return True

    async def wait_member(self, member_id: str) -> bool:
        return await self._admin_scheduling_request(member_id, "wait", None)

    async def sleep_member(self, member_id: str, wake_at: str) -> bool:
        deadline = datetime.fromisoformat(wake_at)
        if deadline.tzinfo is None or deadline <= datetime.now(UTC):
            raise ValueError("wake_at must be a future time with timezone")
        return await self._admin_scheduling_request(
            member_id, "sleep", deadline.astimezone(UTC).isoformat()
        )

    async def _admin_scheduling_request(
        self, member_id: str, action: str, wake_at: str | None
    ) -> bool:
        lock = self._wake_locks.setdefault(member_id, asyncio.Lock())
        async with lock:
            await self._require_live_member(member_id)
            old = self._scheduling_intents.get(member_id)
            agent = self._agents.get(member_id)
            busy = agent is not None and agent.is_busy
            if old is not None and (action == "wait" or busy or old[0] != "sleep"):
                raise StopRejectedError("state_conflict", "another scheduling request is pending")
            phase = "pending" if busy else "committed"
            intent = (action, wake_at, f"admin:{phase}:{uuid4().hex}")
            self._scheduling_intents[member_id] = intent
            try:
                await asyncio.to_thread(self._scheduling_store.put, member_id, *intent)
            except Exception:
                if old is None:
                    self._scheduling_intents.pop(member_id, None)
                else:
                    self._scheduling_intents[member_id] = old
                raise
            timer = self._sleep_tasks.pop(member_id, None)
            if timer is not None:
                timer.cancel()
        await self.publish_scheduling_state(member_id)
        if busy:
            self._launch_lifecycle(self._drain_scheduling_request(member_id, intent))
            return False
        await self._drain_scheduling_request(member_id, intent)
        return True

    async def prepare_scheduling_request(
        self, member_id: str, request: dict[str, Any], run_id: str
    ) -> None:
        action = request["action"]
        if action == "finish":
            return
        if action not in {"sleep", "exit"}:
            raise ValueError("unknown scheduling action")
        wake_at = None
        if action == "sleep":
            deadline = datetime.fromisoformat(request["wake_at"])
            if deadline.tzinfo is None:
                raise ValueError("wake_at must include timezone")
            wake_at = deadline.astimezone(UTC).isoformat()
        lock = self._wake_locks.setdefault(member_id, asyncio.Lock())
        async with lock:
            old = self._scheduling_intents.get(member_id)
            if member_id in self._dead or member_id in self._pending_stops:
                return
            if old is not None and (
                old[0] == "exit" or (action != "exit" and old[2].startswith("admin:"))
            ):
                return
            self._scheduling_intents[member_id] = (action, wake_at, run_id)
            try:
                await asyncio.to_thread(
                    self._scheduling_store.put, member_id, action, wake_at, run_id
                )
            except Exception:
                if old is None:
                    self._scheduling_intents.pop(member_id, None)
                else:
                    self._scheduling_intents[member_id] = old
                raise

    async def apply_program_scheduling(
        self, member_id: str, run_id: str, request: dict[str, Any]
    ) -> None:
        action = request["action"]
        if action not in {"finish", "sleep", "exit"}:
            raise ValueError("unknown scheduling action")
        wake_at = None
        if action == "sleep":
            deadline = datetime.fromisoformat(request["wake_at"])
            if deadline.tzinfo is None:
                raise ValueError("wake_at must include timezone")
            wake_at = deadline.astimezone(UTC).isoformat()
        lock = self._wake_locks.setdefault(member_id, asyncio.Lock())
        async with lock:
            retired = await asyncio.to_thread(
                MailStore(self._paths.mail_database_file()).is_retired, member_id
            )
            blocked = (
                retired
                or member_id in self._dead
                or member_id in self._pending_stops
                or member_id in self._terminating
            )
            intent = await asyncio.to_thread(
                self._scheduling_store.accept_program,
                member_id,
                run_id,
                action,
                wake_at,
                blocked=blocked,
            )
            if intent is None:
                return
            self._scheduling_intents[member_id] = intent
        await self.publish_scheduling_state(member_id)
        if intent[0] == "exit":
            self._launch_lifecycle(
                self.stop_member(member_id, stopped_by=member_id, when_idle=True)
            )
        else:
            self._launch_lifecycle(self._drain_scheduling_request(member_id, intent))

    async def apply_scheduling_request(self, member_id: str, request: dict[str, Any]) -> None:
        if request["action"] == "finish":
            return
        if member_id not in self._scheduling_intents:
            await self.prepare_scheduling_request(member_id, request, "")
        intent = self._scheduling_intents.get(member_id)
        if intent is None:
            return
        if intent[0] == "exit":
            self._launch_lifecycle(
                self.stop_member(member_id, stopped_by=member_id, when_idle=True)
            )
        else:
            self._launch_lifecycle(self._drain_scheduling_request(member_id, intent))

    async def _drain_scheduling_request(
        self, member_id: str, expected: tuple[str, str | None, str]
    ) -> None:
        lock = self._wake_locks.setdefault(member_id, asyncio.Lock())
        while True:
            async with lock:
                if (
                    self._scheduling_intents.get(member_id) != expected
                    or member_id in self._dead
                    or member_id in self._pending_stops
                ):
                    return
                agent = self._agents.get(member_id)
                if agent is None or not agent.is_busy:
                    if agent is not None:
                        await agent.shutdown()
                        self._agents.pop(member_id, None)
                    if expected[0] == "wait":
                        await asyncio.to_thread(self._scheduling_store.delete, member_id)
                        self._scheduling_intents.pop(member_id, None)
                    else:
                        assert expected[1] is not None
                        if expected[2].startswith("admin:pending:"):
                            committed = (
                                expected[0],
                                expected[1],
                                expected[2].replace("admin:pending:", "admin:committed:", 1),
                            )
                            await asyncio.to_thread(
                                self._scheduling_store.put, member_id, *committed
                            )
                            self._scheduling_intents[member_id] = committed
                        self._schedule_deadline(member_id, expected[1])
                    break
            await asyncio.sleep(0.05)
        await self.publish_scheduling_state(member_id)
        if expected[0] == "wait":
            await self._resume_unread_mail(member_id, "admin_wait")

    def _schedule_deadline(self, member_id: str, wake_at: str) -> None:
        previous = self._sleep_tasks.get(member_id)
        if previous is not None:
            previous.cancel()
        intent = self._scheduling_intents[member_id]
        with bind_execution(None):
            self._sleep_tasks[member_id] = asyncio.create_task(
                self._wake_at_deadline(member_id, wake_at, intent)
            )

    async def _wake_at_deadline(
        self, member_id: str, wake_at: str, expected: tuple[str, str | None, str]
    ) -> None:
        try:
            delay = (datetime.fromisoformat(wake_at) - datetime.now(UTC)).total_seconds()
            await asyncio.sleep(max(0.0, delay))
            lock = self._wake_locks.setdefault(member_id, asyncio.Lock())
            async with lock:
                if (
                    self._scheduling_intents.get(member_id) != expected
                    or member_id in self._dead
                    or member_id in self._pending_stops
                ):
                    return
                await asyncio.to_thread(self._scheduling_store.delete, member_id)
                self._scheduling_intents.pop(member_id, None)
            await self.publish_scheduling_state(member_id)
            await self._resume_unread_mail(member_id, "sleep_timer")
        finally:
            if self._sleep_tasks.get(member_id) is asyncio.current_task():
                self._sleep_tasks.pop(member_id, None)

    async def _resume_unread_mail(self, member_id: str, source: str) -> None:
        store = MailStore(self._paths.mail_database_file())
        if member_id in await asyncio.to_thread(store.unread_member_ids):
            await self._on_mail_delivered(
                Event(
                    type=EventType.MAIL_DELIVERED,
                    payload={"recipient": member_id},
                    source=source,
                )
            )

    async def get_agent_status(self, agent_id: str) -> dict[str, Any] | None:
        config = self._agent_info.get_config(agent_id)
        if not config:
            return None

        retired = await asyncio.to_thread(
            MailStore(self._paths.mail_database_file()).is_retired, agent_id
        )
        agent = self._agents.get(agent_id)
        if retired:
            state = "dead"
            self._dead.add(agent_id)
        elif agent is not None and agent.is_busy:
            state = "active"
        elif (
            agent_id in self._scheduling_intents
            and self._scheduling_intents[agent_id][0] == "sleep"
        ):
            state = "sleeping"
        elif agent:
            state = agent.get_state()
        elif agent_id in self._waking:
            state = "waiting"
        else:
            state = "waiting"

        return {
            "id": agent_id,
            "name": config.name,
            "state": state,
            "resident": agent is not None,
            "waking": agent_id in self._waking,
            "error": agent.get_diagnostic_error() if isinstance(agent, MemberRuntime) else None,
            "scheduling_pending": self._scheduling_intents.get(agent_id, (None, None, ""))[0],
            "stop_pending": agent_id in self._pending_stops,
            "wake_at": self._scheduling_intents.get(agent_id, ("", None, ""))[1]
            if state == "sleeping"
            else None,
            "prototype": config.prototype,
            "spawned_by": config.spawned_by,
            "spawn_depth": config.spawn_depth,
        }

    async def get_all_agent_status(self) -> list[dict[str, Any]]:
        return [
            status
            for agent_id in self._agent_info.get_all_ids()
            if (status := await self.get_agent_status(agent_id)) is not None
        ]
