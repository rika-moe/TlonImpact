from typing import TYPE_CHECKING

from tlon.agents.assembly import assemble_member_services
from tlon.agents.create_member import create_member
from tlon.agents.vocabulary import make_member_builtins
from tlon_foundation.events.event_bus import EventBus
from tlon_foundation.logger import get_logger
from tlon_foundation.metrics import MetricsService
from tlon_foundation.paths import TlonPaths
from tlon_foundation.tracing.trace_store import TraceStore
from tlon_mail.mailbox import Mailbox
from tlon_mail.post_office import PostOffice
from tlon_members.agent_registry import AgentRegistry
from tlon_members.config import AgentConfig
from tlon_members.runtime import MemberRuntime
from tlon_prototypes.member_spec import MemberSpec
from tlon_sandbox.gitea_access import GiteaAccessProvider
from tlon_sandbox.gitea_image import GITEA_IMAGE_BUILD_TIMEOUT_SECONDS

if TYPE_CHECKING:
    from tlon_members.config import AgentInfoProvider

logger = get_logger(__name__)


def create_registry(
    event_bus: EventBus,
    agent_info_provider: "AgentInfoProvider",
    tlon_paths: "TlonPaths",
    max_activations: int = 8,
    max_spawn_depth: int = 3,
    run_spawn_quota: int = 2,
    metrics_service: MetricsService | None = None,
    trace_store: TraceStore | None = None,
    post_office: PostOffice | None = None,
    gitea_access: GiteaAccessProvider | None = None,
) -> AgentRegistry:
    host_builtins = make_member_builtins()

    def start_grace(config: AgentConfig) -> float:
        if config.docker.enabled and config.docker.network_mode == "gitea":
            return GITEA_IMAGE_BUILD_TIMEOUT_SECONDS
        return 0

    async def activate(
        registry: AgentRegistry, config: AgentConfig, spec: MemberSpec
    ) -> MemberRuntime:
        mailbox = Mailbox(tlon_paths.mail_database_file(), config.id)
        services = await assemble_member_services(
            config,
            registry=registry,
            agent_info=agent_info_provider,
            tlon_paths=tlon_paths,
            metrics_service=metrics_service,
            trace_store=trace_store,
            gitea_access=gitea_access,
        )

        return create_member(
            member_id=config.id,
            name=config.name,
            event_bus=event_bus,
            spec=spec,
            builtins=host_builtins,
            mailbox=mailbox,
            services=services,
            registry=registry,
            post_office=post_office,
        )

    return AgentRegistry(
        event_bus,
        agent_info_provider,
        tlon_paths,
        max_activations,
        max_spawn_depth,
        run_spawn_quota,
        activate=activate,
        start_grace=start_grace,
        host_builtins=host_builtins,
        post_office=post_office,
    )
