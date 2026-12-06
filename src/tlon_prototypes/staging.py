import shutil
from collections.abc import Callable
from typing import Any

from tlon_foundation.identifiers import new_prototype_id
from tlon_foundation.logger import get_logger
from tlon_foundation.paths import TlonPaths
from tlon_prototypes.behavior_template import (
    BehaviorTemplateError,
    analyze,
    render_module_templates,
)
from tlon_prototypes.catalog import _list_from
from tlon_prototypes.info import (
    BEHAVIOR_FILE,
    LESSONS_FILE,
    METADATA_FILE,
    PrototypeInfo,
    _is_prototype_dir,
    _read_metadata,
    _resolve_parent_generation,
    _validate_display_name,
    _validate_name,
)
from tlon_prototypes.ports import PrototypeError
from tlon_prototypes.publication import publish_directory
from tlon_prototypes.reviews import staging_lock
from tlon_prototypes.sources import program_digest, read_module_sources
from tlosure.edn import Keyword, dumps, loads

ProgramValidator = Callable[[str, dict[str, str]], object]

logger = get_logger(__name__)




def _validate_behavior(
    behavior_edn: str, *, validate: ProgramValidator, modules: dict[str, str] | None = None
) -> str:
    spec_text = behavior_edn if behavior_edn.endswith("\n") else behavior_edn + "\n"
    try:
        template = analyze(spec_text, modules)
        validate(
            template.standin_text,
            render_module_templates(spec_text, modules or {}, {}, standins=True),
        )
    except (BehaviorTemplateError, ValueError) as e:
        raise PrototypeError(f"behavior program validation failed: {e}") from e
    return spec_text


def write_staging_prototype(
    behavior_edn: str,
    *,
    validate: ProgramValidator,
    display_name: str,
    description: str = "",
    author_id: str = "",
    parent: str | None = None,
    proposal_note: str | None = None,
    lessons: str | None = None,
    modules: dict[str, str] | None = None,
    tlon_paths: TlonPaths,
) -> PrototypeInfo:
    p = tlon_paths
    _validate_display_name(display_name)
    generation = _resolve_parent_generation(parent, p) if parent is not None else 1
    spec_text = _validate_behavior(behavior_edn, validate=validate, modules=modules)

    name = new_prototype_id()
    if (p.prototypes_dir() / name).exists() or (p.prototypes_staging_dir() / name).exists():
        raise PrototypeError(f"prototype '{name}' already exists")
    staging_dir = p.prototypes_staging_dir() / name

    metadata: dict[Any, Any] = {
        Keyword("name"): Keyword(name),
        Keyword("display-name"): display_name,
        Keyword("description"): description,
        Keyword("trusted"): False,
        Keyword("author"): author_id,
        Keyword("generation"): generation,
    }
    if parent is not None:
        metadata[Keyword("parent")] = Keyword(parent)
    if proposal_note:
        metadata[Keyword("proposal-note")] = proposal_note
    metadata[Keyword("program-digest")] = program_digest(spec_text, modules or {})
    files = {BEHAVIOR_FILE: spec_text, METADATA_FILE: dumps(metadata) + "\n"}
    if lessons:
        files[LESSONS_FILE] = lessons
    files.update({f"modules/{name}": source for name, source in (modules or {}).items()})
    publish_directory(staging_dir, files)

    logger.info(
        "staging_prototype_written",
        name=name,
        author_id=author_id,
        parent=parent,
        generation=generation,
    )
    return _read_metadata(staging_dir)


def list_staging_prototypes(tlon_paths: TlonPaths) -> list[PrototypeInfo]:
    return _list_from((tlon_paths).prototypes_staging_dir())


def approve_prototype(name: str, tlon_paths: TlonPaths, *, validate: ProgramValidator) -> PrototypeInfo:
    with staging_lock(tlon_paths):
        return _approve_prototype_locked(name, tlon_paths, validate)


def _approve_prototype_locked(name: str, tlon_paths: TlonPaths, validate: ProgramValidator) -> PrototypeInfo:
    p = tlon_paths
    _validate_name(name)
    staging_dir = p.prototypes_staging_dir() / name
    if not _is_prototype_dir(staging_dir):
        raise PrototypeError(f"no staged prototype named '{name}'")
    target_dir = p.prototypes_dir() / name
    if target_dir.exists():
        raise PrototypeError(f"prototype '{name}' already exists in the trusted library")

    raw_text = (staging_dir / BEHAVIOR_FILE).read_text(encoding="utf-8")
    try:
        modules = read_module_sources(staging_dir / "modules")
    except ValueError as e:
        raise PrototypeError(str(e)) from e
    _validate_behavior(raw_text, validate=validate, modules=modules)
    metadata_file = staging_dir / METADATA_FILE
    data: dict[Any, Any] = {}
    if metadata_file.is_symlink():
        raise PrototypeError("prototype metadata must not be a symlink")
    if metadata_file.exists():
        parsed = loads(metadata_file.read_text(encoding="utf-8"))
        if isinstance(parsed, dict):
            data = dict(parsed)
    data[Keyword("trusted")] = True
    data[Keyword("program-digest")] = program_digest(raw_text, modules)
    data.setdefault(Keyword("name"), Keyword(name))
    data.setdefault(Keyword("display-name"), name)
    data.setdefault(Keyword("description"), "")
    files: dict[str, str | bytes] = {BEHAVIOR_FILE: raw_text, METADATA_FILE: dumps(data) + "\n"}
    files.update({f"modules/{path}": source for path, source in modules.items()})
    for source in sorted(staging_dir.rglob("*")):
        if source.is_symlink():
            raise PrototypeError(f"symlink is not allowed: {source}")
        if source.is_file():
            relative = source.relative_to(staging_dir).as_posix()
            if relative not in files:
                files[relative] = source.read_bytes()
    publish_directory(target_dir, files)
    shutil.rmtree(staging_dir)

    logger.info("prototype_approved", name=name, author=str(data.get("author") or ""))
    return _read_metadata(target_dir)


def reject_prototype(name: str, tlon_paths: TlonPaths) -> None:
    with staging_lock(tlon_paths):
        _reject_prototype_locked(name, tlon_paths)


def _reject_prototype_locked(name: str, tlon_paths: TlonPaths) -> None:
    p = tlon_paths
    _validate_name(name)
    staging_root = p.prototypes_staging_dir().resolve()
    if (staging_root / name).is_symlink():
        raise PrototypeError("staged prototype must not be a symlink")
    target = (staging_root / name).resolve()
    if target.parent != staging_root:
        raise PrototypeError(f"prototype name '{name}' resolves outside the staging area")
    if not target.is_dir():
        raise PrototypeError(f"no staged prototype named '{name}'")
    shutil.rmtree(target)
    logger.info("prototype_rejected", name=name)
