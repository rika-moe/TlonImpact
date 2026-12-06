import hashlib
from dataclasses import replace

from tlon.agents.program_package import validate_program_sources
from tlon_foundation.paths import TlonPaths
from tlon_members.frozen_work import legacy_work_error
from tlon_members.recovery import RecoveryBlockedError
from tlon_prototypes.member_spec import MemberSpec
from tlon_prototypes.sources import read_module_sources
from tlosure.builtins import Builtin
from tlosure.edn import loads


def read_member_spec(agent_id: str, *, tlon_paths: TlonPaths) -> MemberSpec:
    text = tlon_paths.agent_behavior_file(agent_id).read_text(encoding="utf-8")
    member = MemberSpec.from_edn(loads(text))
    source_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    modules = read_module_sources(tlon_paths.agent_behavior_file(agent_id).parent / "modules")
    return replace(member, source_hash=source_hash, module_sources=modules)


def load_member_spec(
    agent_id: str,
    *,
    tlon_paths: TlonPaths,
    builtins: dict[str, Builtin] | None = None,
) -> MemberSpec:
    diagnostic = legacy_work_error(agent_id, tlon_paths)
    if diagnostic:
        raise RecoveryBlockedError(diagnostic)
    member = read_member_spec(agent_id, tlon_paths=tlon_paths)
    admitted = validate_program_sources(member.to_edn(), member.module_sources, builtins)
    return replace(admitted, source_hash=member.source_hash)
