from functools import cache

from tlon_members.model.operations import model_operation_definitions
from tlon_members.operations.context import member_context_operation
from tlon_members.operations.identity import identity_operation_definitions
from tlon_members.operations.lifecycle import lifecycle_operation_definitions
from tlon_members.operations.observability import observability_operation_definitions
from tlon_members.operations.registry import make_registry_query_operations
from tlon_members.operations.runs import run_operation_definitions, run_read_operation_definitions
from tlon_members.operations.state import state_operation_definitions
from tlon_members.operations.tasks import task_operation_definitions
from tlon_operations.core import Operation
from tlon_server.runtime.operations.evolution import evolution_operation_definitions
from tlon_server.runtime.operations.filesystem import filesystem_operation_definitions
from tlon_server.runtime.operations.mail import mail_operation_definitions
from tlon_server.runtime.operations.shell import shell_operation_definitions
from tlon_server.runtime.operations.time import time_operation_definitions


@cache
def host_operation_definitions() -> tuple[Operation, ...]:
    return tuple(
        operation
        for factory in (
            lambda: (member_context_operation(),),
            evolution_operation_definitions,
            lifecycle_operation_definitions,
            make_registry_query_operations,
            model_operation_definitions,
            mail_operation_definitions,
            filesystem_operation_definitions,
            shell_operation_definitions,
            time_operation_definitions,
            run_read_operation_definitions,
            task_operation_definitions,
            identity_operation_definitions,
            observability_operation_definitions,
            state_operation_definitions,
            run_operation_definitions,
        )
        for operation in factory()
    )
