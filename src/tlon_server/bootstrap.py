import asyncio
from dataclasses import dataclass

from tlon_arena.runner import ArenaRunner
from tlon_foundation.events.event_bus import EventBus
from tlon_foundation.logger import get_logger
from tlon_foundation.metrics import MetricsService
from tlon_foundation.paths import TlonPaths
from tlon_foundation.settings import Settings
from tlon_foundation.tracing.trace_store import FileTraceStore
from tlon_mail.gateways import ExternalGatewayRegistry
from tlon_mail.post_office import PostOffice
from tlon_mail.resolver import RecipientResolver
from tlon_members.agent_registry import AgentRegistry
from tlon_members.config import ConfigService
from tlon_members.guardian_provider import GuardianAgentInfoProvider
from tlon_members.retirement import RetirementCeremony
from tlon_members.runtime import MemberRuntime
from tlon_sandbox.resource_monitor import ContainerResourceMonitor
from tlon_server.application.arena import ArenaFacade
from tlon_server.application.config import ConfigFacade
from tlon_server.application.events import EventsFacade
from tlon_server.application.gitea import GiteaFacade
from tlon_server.application.mail import MailFacade
from tlon_server.application.members import MembersFacade
from tlon_server.application.observability import ObservabilityFacade
from tlon_server.application.prototypes import PrototypesFacade
from tlon_server.integrations.github_adapter import GitHubAdapter
from tlon_server.integrations.human_adapter import AdapterManager
from tlon_server.runtime.adam import make_adam
from tlon_server.runtime.bootstrap import bootstrap_society
from tlon_server.runtime.create_registry import create_registry
from tlon_server.runtime.prototype_admission import instantiate

logger = get_logger(__name__)


@dataclass
class Runtime:

    event_bus: EventBus
    config_service: ConfigService
    resource_monitor: ContainerResourceMonitor
    metrics_service: MetricsService
    trace_store: FileTraceStore
    agent_registry: AgentRegistry
    retirement_ceremony: RetirementCeremony
    adam: MemberRuntime
    gateway_registry: ExternalGatewayRegistry
    adapter_manager: AdapterManager
    post_office: PostOffice
    github_adapter: GitHubAdapter | None

    members: MembersFacade
    mail: MailFacade
    prototypes: PrototypesFacade
    observability: ObservabilityFacade
    configs: ConfigFacade
    events: EventsFacade
    arena: ArenaFacade
    gitea: GiteaFacade

    async def shutdown(self) -> None:
        await self.gitea.shutdown()
        await self.adam.shutdown()
        if self.github_adapter:
            await self.github_adapter.shutdown()
        await self.agent_registry.shutdown()
        await self.retirement_ceremony.shutdown()
        await self.metrics_service.shutdown()
        await self.resource_monitor.shutdown()
        await self.adapter_manager.shutdown()
        await self.event_bus.shutdown()
        logger.info("runtime_stopped")


async def build_runtime(runtime_paths: TlonPaths, settings: Settings) -> Runtime:
    bootstrap_society(runtime_paths)

    event_bus = EventBus()
    await event_bus.initialize()
    logger.info("component_initialized", component="event_bus")

    config_service = ConfigService(event_bus=event_bus, tlon_home=runtime_paths.tlon_home())
    await config_service.initialize()

    resource_monitor = ContainerResourceMonitor(memory_budget=settings.container_memory_budget)
    await resource_monitor.initialize()
    logger.info("component_initialized", component="resource_monitor")

    metrics_service = MetricsService(
        event_bus=event_bus, container_stats=resource_monitor.stats_snapshot
    )
    await metrics_service.initialize()
    logger.info("component_initialized", component="metrics_service")

    trace_store = FileTraceStore(data_dir=runtime_paths.traces_dir())
    logger.info("component_initialized", component="trace_store")

    guardian_info = GuardianAgentInfoProvider(config_service)
    gateway_registry = ExternalGatewayRegistry()
    resolver = RecipientResolver(guardian_info, runtime_paths, gateway_registry.owner_of)
    post_office = PostOffice(event_bus, resolver, runtime_paths)
    await asyncio.to_thread(post_office.store.initialize)

    gitea = GiteaFacade(
        runtime_paths,
        port=settings.gitea_port,
        members=lambda: {key: config.name for key, config in config_service.agents.items()},
        post_office=post_office,
    )

    agent_registry = create_registry(
        event_bus=event_bus,
        agent_info_provider=config_service,
        tlon_paths=runtime_paths,
        metrics_service=metrics_service,
        trace_store=trace_store,
        post_office=post_office,
        gitea_access=gitea.execution_access,
    )
    for agent_id in config_service.agents:
        agent_registry.register(agent_id)
    await agent_registry.initialize()
    logger.info("agents_loaded", agent_count=len(agent_registry.get_all_ids()))

    retirement_ceremony = RetirementCeremony(event_bus=event_bus, tlon_paths=runtime_paths)
    await retirement_ceremony.initialize()
    logger.info("component_initialized", component="retirement_ceremony")

    adam = make_adam(
        event_bus=event_bus,
        agent_registry=agent_registry,
        tlon_paths=runtime_paths,
        post_office=post_office,
    )
    await adam.initialize()
    logger.info("component_initialized", component="adam")

    adapter_manager = AdapterManager(
        event_bus=event_bus,
        post_office=post_office,
        tlon_paths=runtime_paths,
    )
    await adapter_manager.initialize()

    github_adapter: GitHubAdapter | None = None
    if settings.github_webhook_secret:
        github_adapter = GitHubAdapter(
            event_bus=event_bus,
            agent_info_provider=config_service,
            gateway_registry=gateway_registry,
            post_office=post_office,
            tlon_paths=runtime_paths,
            recipient_id=settings.github_recipient or None,
            github_token=settings.github_token or None,
        )
        await github_adapter.initialize()
        logger.info(
            "component_initialized",
            component="github_adapter",
            recipient=settings.github_recipient or None,
            egress_enabled=bool(settings.github_token),
        )
    else:
        logger.info("github_webhook_not_configured")

    arena_runner = ArenaRunner(
        instantiate_member=instantiate,
        tlon_paths=runtime_paths,
        runtime_factory=lambda arena_paths: build_runtime(arena_paths, settings),
        settings=settings,
    )
    return Runtime(
        event_bus=event_bus,
        config_service=config_service,
        resource_monitor=resource_monitor,
        metrics_service=metrics_service,
        trace_store=trace_store,
        agent_registry=agent_registry,
        retirement_ceremony=retirement_ceremony,
        adam=adam,
        gateway_registry=gateway_registry,
        adapter_manager=adapter_manager,
        post_office=post_office,
        github_adapter=github_adapter,
        members=MembersFacade(agent_registry=agent_registry, tlon_paths=runtime_paths),
        mail=MailFacade(
            adapter_manager=adapter_manager,
            agent_registry=agent_registry,
            tlon_paths=runtime_paths,
        ),
        prototypes=PrototypesFacade(tlon_paths=runtime_paths),
        observability=ObservabilityFacade(
            trace_store=trace_store,
            metrics_service=metrics_service,
            logs_dir=runtime_paths.logs_dir(),
        ),
        configs=ConfigFacade(config_service=config_service, tlon_paths=runtime_paths),
        events=EventsFacade(
            event_bus=event_bus,
            adapter_manager=adapter_manager,
            github_adapter=github_adapter,
        ),
        arena=ArenaFacade(tlon_paths=runtime_paths, runner=arena_runner),
        gitea=gitea,
    )
