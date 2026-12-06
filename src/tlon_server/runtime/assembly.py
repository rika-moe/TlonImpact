import asyncio
import threading
from functools import partial
from typing import TYPE_CHECKING

from tlon_foundation.execution import MemberWriteGate
from tlon_foundation.logger import get_logger
from tlon_foundation.metrics import MetricsService
from tlon_foundation.paths import TlonPaths
from tlon_foundation.tracing.trace_store import TraceStore
from tlon_gitea.execution_access import GiteaAccessProvider
from tlon_gitea.execution_profile import GiteaExecutionProfile
from tlon_mail.mail import address_for_member
from tlon_mail.mailbox import Mailbox
from tlon_mail.store import MailStore
from tlon_members.config import AgentConfig, LLMConfig
from tlon_members.context_builder import ContextBuilder
from tlon_members.health import orphan_mail_provider
from tlon_members.mail_stats import mail_stats_provider
from tlon_members.model.client import LLMClient
from tlon_members.model.limits import resolve_model_limits
from tlon_members.operations.context import member_context_operation
from tlon_members.operations.identity import make_identity_operations
from tlon_members.operations.observability import make_observability_operations
from tlon_members.operations.runs import make_run_read_operations
from tlon_members.operations.tasks import make_task_operations
from tlon_members.reputation import reputation_provider
from tlon_members.run_journal import RunJournal
from tlon_members.tasks.manager import TaskManager
from tlon_members.tool_executor import ToolExecutor
from tlon_prototypes.catalog import list_prototypes
from tlon_prototypes.lineage import get_prototype_lineage
from tlon_prototypes.reviews import (
    read_prototype,
    recover_prototype_review,
    submit_prototype_review,
)
from tlon_prototypes.staging import list_staging_prototypes
from tlon_sandbox.device import AuditedExecutionDevice, ExecutionDevice
from tlon_sandbox.docker_runtime import AGENT_HOME_CONTAINER_PATH, DockerRuntime
from tlon_sandbox.filesystem import MemberFilesystemService
from tlon_sandbox.shell import MemberShellService
from tlon_server.runtime.create_member import MemberServices
from tlon_server.runtime.operations.evolution import make_evolution_operations
from tlon_server.runtime.operations.filesystem import make_filesystem_operations
from tlon_server.runtime.operations.prototypes.get_lineage import PrototypeLineage
from tlon_server.runtime.operations.prototypes.list_prototypes import PrototypeCatalog
from tlon_server.runtime.operations.prototypes.list_staging import StagingCatalog
from tlon_server.runtime.operations.prototypes.write_prototype import PrototypeWriter
from tlon_server.runtime.operations.shell import make_shell_operations
from tlon_server.runtime.operations.time import time_operation_definitions
from tlon_server.runtime.program_package import check_program_sources
from tlon_server.runtime.prototype_admission import write_staging_prototype

if TYPE_CHECKING:
    from tlon_members.agent_registry import AgentRegistry
    from tlon_members.config import AgentInfoProvider

logger = get_logger(__name__)


async def _create_docker_runtime(
    config: AgentConfig, paths: TlonPaths, gitea_access: GiteaAccessProvider | None = None
) -> DockerRuntime:
    ownership = threading.Lock()
    abandoned = False
    runtime: DockerRuntime | None = None

    def construct() -> None:
        nonlocal runtime
        profile = GiteaExecutionProfile(gitea_access) if config.docker.network_mode == "gitea" else None
        created = DockerRuntime(config.docker, config.id, paths, profile=profile)
        with ownership:
            if not abandoned:
                runtime = created
                return
        created.close()

    try:
        await asyncio.to_thread(construct)
    except asyncio.CancelledError:
        with ownership:
            abandoned = True
            created, runtime = runtime, None
        if created is not None:
            created.close()
        raise
    assert runtime is not None
    try:
        if config.docker.network_mode == "gitea":
            await runtime.prepare()
    except BaseException:
        runtime.close()
        raise
    return runtime


def _build_llm_config(file_config: LLMConfig | None, agent_id: str) -> LLMConfig:
    if file_config is None or file_config.model_name is None:
        raise ValueError(
            f"member '{agent_id}' 未配置模型：在 agent.yaml 的 llm.model_name "
            "声明 provider/model（或经 WebUI 成员编辑设置）"
        )
    return resolve_model_limits(file_config)


async def assemble_member_services(
    config: AgentConfig,
    *,
    registry: "AgentRegistry",
    agent_info: "AgentInfoProvider",
    tlon_paths: TlonPaths,
    metrics_service: MetricsService | None = None,
    trace_store: TraceStore | None = None,
    gitea_access: GiteaAccessProvider | None = None,
) -> MemberServices:
    llm_config = _build_llm_config(config.llm, config.id)
    llm_client = LLMClient(llm_config, agent_id=config.id, tlon_paths=tlon_paths)

    write_gate = MemberWriteGate()

    task_manager = TaskManager(
        agent_id=config.id,
        tlon_paths=tlon_paths,
    )

    docker_runtime: ExecutionDevice | None = None
    if not config.docker.enabled:
        logger.info("execution_device_disabled", agent_id=config.id)
    else:
        try:
            docker_runtime = AuditedExecutionDevice(
                await _create_docker_runtime(config, tlon_paths, gitea_access), agent_id=config.id
            )
        except Exception as e:
            logger.warning("docker_unavailable", agent_name=config.name, error=str(e))

    tool_executor = ToolExecutor()

    context_reader = ContextBuilder(
        config,
        Mailbox(tlon_paths.mail_database_file(), config.id),
        task_manager,
        address_for_member(config.id),
        RunJournal(config.id, tlon_paths),
        tlon_paths=tlon_paths,
    )
    operations = [
        *time_operation_definitions(),
        member_context_operation(context_reader, tool_executor.list_tools),
    ]
    shell_service = None
    workspace = tlon_paths.agent_workspace_dir(config.id)
    workspace.mkdir(parents=True, exist_ok=True)
    filesystem = MemberFilesystemService(
        config.docker,
        docker_runtime,
        [*config.tool.allowed_paths, AGENT_HOME_CONTAINER_PATH],
        config.tool.allowed_paths,
        workspace=workspace,
    )
    filesystem_operations = make_filesystem_operations(filesystem)
    operations.extend(filesystem_operations)
    if config.docker.enabled and docker_runtime is not None:
        shell_service = MemberShellService(config.docker, docker_runtime)
        operations.extend(make_shell_operations(shell_service))
    operations.extend(
        make_evolution_operations(
            config.id,
            program_checker=check_program_sources,
            catalog=PrototypeCatalog(lister=partial(list_prototypes, tlon_paths=tlon_paths)),
            staging=StagingCatalog(lister=partial(list_staging_prototypes, tlon_paths=tlon_paths)),
            lineage=PrototypeLineage(lineage=partial(get_prototype_lineage, tlon_paths=tlon_paths)),
            prototype_reader=partial(read_prototype, tlon_paths=tlon_paths),
            review_submitter=partial(submit_prototype_review, tlon_paths=tlon_paths),
            review_recoverer=partial(recover_prototype_review, tlon_paths=tlon_paths),
            writer=PrototypeWriter(
                author_id=config.id,
                writer=partial(write_staging_prototype, tlon_paths=tlon_paths),
            ),
        )
    )
    operations.extend(make_run_read_operations(RunJournal(config.id, tlon_paths), config.id))
    operations.extend(make_task_operations(task_manager))
    operations.extend(make_identity_operations(tlon_paths, config.id))
    operations.extend(
        make_observability_operations(
            member_id=config.id,
            mail_stats_provider=mail_stats_provider(tlon_paths),
            reputation_provider=reputation_provider(
                tlon_paths,
                member_ids=lambda: (
                    sorted(agent_info.get_all_ids())
                    + MailStore(tlon_paths.mail_database_file()).known_human_ids()
                ),
            ),
            orphan_provider=orphan_mail_provider(tlon_paths, agent_info=agent_info),
            metrics_snapshot=metrics_service.snapshot if metrics_service else None,
            trace_store=trace_store,
        )
    )
    logger.debug(
        "operations_assembled",
        agent_name=config.name,
        operation_count=len(operations),
    )

    per_tool_timeout = config.tool.per_timeout

    return MemberServices(
        config=config.model_copy(update={"llm": llm_config}),
        llm_client=llm_client,
        write_gate=write_gate,
        task_manager=task_manager,
        tool_executor=tool_executor,
        tlon_paths=tlon_paths,
        per_tool_timeout=per_tool_timeout,
        registry=registry,
        docker_runtime=docker_runtime,
        operations=tuple(operations),
        shell_service=shell_service,
    )
