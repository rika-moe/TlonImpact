from typing import Any

from tlon_foundation.logger import get_logger
from tlon_foundation.paths import TlonPaths
from tlon_prototypes.behavior_template import (
    BehaviorTemplateError,
    analyze,
    render_module_templates,
    render_template,
)
from tlon_prototypes.info import (
    BEHAVIOR_FILE,
    METADATA_FILE,
    _is_prototype_dir,
    _validate_name,
)
from tlon_prototypes.ports import PrototypeError
from tlon_prototypes.sources import program_digest, read_module_sources
from tlon_prototypes.staging import ProgramValidator, _validate_behavior
from tlosure.edn import loads

logger = get_logger(__name__)


def render_prototype(prototype_name: str, params: dict[str, Any] | None, *, tlon_paths: TlonPaths, validate: ProgramValidator) -> tuple[str, dict[str, str]]:
    p = tlon_paths
    _validate_name(prototype_name)
    proto_dir = p.prototypes_dir() / prototype_name
    if not _is_prototype_dir(proto_dir):
        raise PrototypeError(f"prototype '{prototype_name}' not found under {p.prototypes_dir()}")
    behavior_file = proto_dir / BEHAVIOR_FILE
    raw_text = behavior_file.read_text(encoding="utf-8")

    try:
        modules = read_module_sources(proto_dir / "modules")
    except ValueError as e:
        raise PrototypeError(str(e)) from e
    info = analyze(raw_text, modules)
    metadata_file = proto_dir / METADATA_FILE
    if metadata_file.is_symlink() or not metadata_file.is_file():
        raise PrototypeError("module program requires trusted package metadata")
    metadata = loads(metadata_file.read_text(encoding="utf-8"))
    if not metadata.get("trusted", False) or metadata.get("program-digest") != program_digest(
        raw_text, modules
    ):
        raise PrototypeError("prototype program differs from its approved package")
    if info.has_parameters:
        if params is None:
            raise PrototypeError(
                f"prototype '{prototype_name}' declares "
                f":parameters {sorted(info.placeholders)!r} — "
                f"params must be provided at instantiation"
            )
        try:
            behavior_text = render_template(raw_text, params, modules)
            modules = render_module_templates(raw_text, modules, params)
        except BehaviorTemplateError as e:
            raise PrototypeError(f"prototype '{prototype_name}' parameter error: {e}") from e
    else:
        if params:
            raise PrototypeError(
                f"prototype '{prototype_name}' does not declare "
                f":parameters, but params were provided"
            )
        behavior_text = raw_text

    behavior_text = _validate_behavior(behavior_text, validate=validate, modules=modules)

    return behavior_text, modules
