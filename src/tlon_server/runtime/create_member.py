from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from tlon_foundation.events.event_bus import EventBus
from tlon_foundation.execution import MemberWriteGate
from tlon_foundation.logger import get_logger
from tlon_foundation.paths import TlonPaths
from tlon_mail.mailbox import Mailbox
from tlon_mail.member_mail import MemberMailService
from tlon_mail.post_office import PostOffice
from tlon_members.config import AgentConfig
from tlon_members.lifecycle_service.service import LifecycleService
from tlon_members.model.client import LLMClient
from tlon_members.model.operations import make_model_operations
from tlon_members.operations.lifecycle import make_lifecycle_operations
from tlon_members.operations.registry import make_registry_query_operations
from tlon_members.operations.registry_queries import RegistryQueries
from tlon_members.operations.runs import make_run_operations
from tlon_members.operations.state import make_state_operations
from tlon_members.program_store import ProgramStore
from tlon_members.runtime import MemberRuntime
from tlon_members.tasks.manager import TaskManager
from tlon_members.tool_executor import ToolExecutor
from tlon_operations.core import CallContext, Operation, OperationExecutor, OperationRegistry
from tlon_operations.dsl import DSLAdapter
from tlon_operations.invocation import registry_identity
from tlon_operations.tool_dispatch import ToolDispatch
from tlon_prototypes.member_spec import (
    MemberSpec,
)
from tlon_sandbox.shell import MemberShellService
from tlon_server.runtime.operations.definitions import host_operation_definitions
from tlon_server.runtime.operations.mail import make_mail_operations
from tlon_server.runtime.operations.time import time_operation_definitions
from tlosure.builtins import Builtin

if TYPE_CHECKING:
    from tlon_members.agent_registry import AgentRegistry
    from tlon_sandbox.device import ExecutionDevice

logger = get_logger(__name__)


@dataclass
class MemberServices:
    config: AgentConfig
    llm_client: LLMClient
    task_manager: TaskManager
    tool_executor: ToolExecutor
    tlon_paths: TlonPaths
    write_gate: MemberWriteGate
    per_tool_timeout: float = 30.0
    registry: "AgentRegistry | None" = None
    docker_runtime: "ExecutionDevice | None" = None
    operations: tuple[Operation, ...] = ()
    shell_service: MemberShellService | None = None

    @property
    def token_budget(self) -> int:
        return self.config.program_token_budget

    @property
    def rescan_interval(self) -> float:
        return self.config.mail_rescan_interval_seconds

    def load_tasks(self) -> None:
        self.task_manager.load()

    def model_configuration(self) -> dict[str, Any]:
        return self.llm_client.configuration_snapshot()

    async def close_devices(self, member_id: str) -> None:
        if self.shell_service is not None:
            await self.shell_service.shutdown()
        docker_runtime = self.docker_runtime
        if docker_runtime is not None:
            try:
                docker_runtime.close()
            except Exception as e:
                logger.warning(
                    "docker_runtime_close_error",
                    member_id=member_id,
                    error=str(e),
                )


def create_member(
    *,
    member_id: str,
    name: str,
    event_bus: EventBus,
    spec: MemberSpec,
    builtins: dict[str, Builtin],
    mailbox: Mailbox | None = None,
    post_office: PostOffice | None = None,
    services: MemberServices | None = None,
    registry: "AgentRegistry | None" = None,
    tlon_paths: TlonPaths | None = None,
) -> MemberRuntime:
    paths = services.tlon_paths if services else tlon_paths
    if registry is None and services is not None:
        registry = services.registry
    store = ProgramStore(
        paths.agent_program_database_file(member_id) if paths else None,
        build_id=registry_identity(builtins),
    )

    async def publish_request(
        action: str, agent_id: str, reason: str
    ) -> None:
        await member.request_member_lifecycle(action, agent_id, reason)

    async def system_prompt() -> str:
        return await member.program_system_prompt()

    operations = list(services.operations) if services else []
    operations.extend(
        make_lifecycle_operations(
            LifecycleService(
                member_id,
                registry=registry,
                directory=registry,
                state_reader=registry,
                publish_request=publish_request,
                start_all_candidates=registry.boot_candidates if registry is not None else None,
            )
        )
    )
    if registry is not None:
        operations.extend(make_registry_query_operations(RegistryQueries(registry)))
    operations.extend(make_state_operations(store))
    operations.extend(make_run_operations(store, member_id))
    if services is not None:
        operations.extend(
            make_model_operations(
                services.llm_client,
                system_prompt,
                tool_definitions=services.tool_executor.get_tool_definitions,
                event_bus=event_bus,
                member_id=member_id,
                model_name=services.llm_client.config.model_name or "",
                request_timeout=services.llm_client.config.request_timeout,
            )
        )
    if not any(operation.name == "time-now" for operation in operations):
        operations.extend(time_operation_definitions())
    if mailbox is not None and post_office is not None:
        mail_service = MemberMailService(member_id, mailbox, post_office)
        operations.extend(make_mail_operations(mail_service))
    host_names = {operation.name for operation in host_operation_definitions()}
    host_builtins = {name: builtin for name, builtin in builtins.items() if name not in host_names}
    operation_executor = OperationExecutor(
        OperationRegistry(operations),
        CallContext(member_id, "member", "member"),
        store,
        event_bus=event_bus,
        default_timeout=services.per_tool_timeout if services is not None else 30.0,
        write_gate=services.write_gate if services is not None else None,
    )
    adapter = DSLAdapter(
        operation_executor,
        ToolDispatch(operation_executor, services.tool_executor.get_tool_definitions)
        if services is not None
        else None,
    )
    member = MemberRuntime(
        member_id=member_id,
        name=name,
        event_bus=event_bus,
        spec=spec,
        builtins=host_builtins,
        mailbox=mailbox,
        post_office=post_office,
        services=services,
        registry=registry,
        tlon_paths=paths,
        program_store=store,
        operation_executor=operation_executor,
        operation_adapter=adapter,
    )
    return member
