from typing import Any

from tlon.agents.vocabulary import make_member_builtins
from tlon_members.program_package import compile_program
from tlon_prototypes.member_spec import MemberSpec, MemberSpecValidationError
from tlon_prototypes.sources import program_digest
from tlosure.builtins import Builtin
from tlosure.edn import EDNParseError
from tlosure.modules import ModuleError


def program_builtins(builtins: dict[str, Builtin] | None = None) -> dict[str, Builtin]:
    return make_member_builtins() if builtins is None else dict(builtins)


def validate_program_sources(
    behavior: str, modules: dict[str, str], builtins: dict[str, Builtin] | None = None
) -> MemberSpec:
    return compile_program(behavior, modules, program_builtins(builtins))


def check_program_sources(behavior: str, modules: dict[str, Any]) -> dict[str, Any]:
    from tlon.evolution.write_prototype import require_bundle
    from tlon_operations.schema import RejectedError

    digest = program_digest(behavior, modules)
    try:
        behavior, sources = require_bundle(behavior, modules)
        validate_program_sources(behavior, sources)
    except (MemberSpecValidationError, RejectedError, EDNParseError, ModuleError) as error:
        return {"valid": False, "digest": digest, "diagnostics": [{"message": str(error)}]}
    return {"valid": True, "digest": digest, "diagnostics": []}
