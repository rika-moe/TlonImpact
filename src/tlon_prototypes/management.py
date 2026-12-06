import shutil
from typing import Any

from tlon_foundation.identifiers import new_prototype_id
from tlon_foundation.logger import get_logger
from tlon_foundation.paths import TlonPaths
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
from tlon_prototypes.staging import ProgramValidator, _validate_behavior
from tlosure.edn import Keyword, dumps, loads

logger = get_logger(__name__)


def write_trusted_prototype(
    behavior_edn: str,
    *,
    validate: ProgramValidator,
    display_name: str,
    description: str = "",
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
    proto_dir = p.prototypes_dir() / name
    metadata: dict[Any, Any] = {
        Keyword("name"): Keyword(name),
        Keyword("display-name"): display_name,
        Keyword("description"): description,
        Keyword("trusted"): True,
        Keyword("generation"): generation,
    }
    if parent is not None:
        metadata[Keyword("parent")] = Keyword(parent)
    if proposal_note:
        metadata[Keyword("proposal-note")] = proposal_note
    metadata[Keyword("program-digest")] = program_digest(spec_text, modules or {})
    files = {BEHAVIOR_FILE: spec_text, METADATA_FILE: dumps(metadata) + "\n"}
    files.update({f"modules/{path}": text for path, text in (modules or {}).items()})
    if lessons:
        files[LESSONS_FILE] = lessons
    publish_directory(proto_dir, files)

    logger.info("trusted_prototype_written", name=name)
    return _read_metadata(proto_dir)


def update_prototype(
    name: str,
    *,
    validate: ProgramValidator,
    display_name: str | None = None,
    description: str | None = None,
    behavior_edn: str | None = None,
    parent: str | None = None,
    proposal_note: str | None = None,
    lessons: str | None = None,
    modules: dict[str, str] | None = None,
    staging: bool = False,
    tlon_paths: TlonPaths,
) -> PrototypeInfo:
    with staging_lock(tlon_paths):
        p = tlon_paths
        _validate_name(name)
        root = p.prototypes_staging_dir() if staging else p.prototypes_dir()
        proto_dir = root / name
        if not _is_prototype_dir(proto_dir):
            where = "staging area" if staging else "trusted library"
            raise PrototypeError(f"no prototype named '{name}' in the {where}")
        if (
            display_name is None
            and description is None
            and behavior_edn is None
            and parent is None
            and proposal_note is None
            and lessons is None
            and modules is None
        ):
            raise PrototypeError(
                "nothing to update: provide display_name, description, behavior_edn, "
                "parent, proposal_note or lessons"
            )

        if display_name is not None:
            _validate_display_name(display_name)

        parent_generation: int | None = None
        if parent is not None:
            parent_generation = _resolve_parent_generation(parent, p)
        try:
            package_modules = (
                read_module_sources(proto_dir / "modules") if modules is None else modules
            )
        except ValueError as e:
            raise PrototypeError(str(e)) from e
        old_behavior = (proto_dir / BEHAVIOR_FILE).read_text(encoding="utf-8")
        _validate_behavior(
            old_behavior if behavior_edn is None else behavior_edn,
            validate=validate,
            modules=package_modules,
        )
        if behavior_edn is not None or modules is not None:
            raise PrototypeError(
                "module program packages are immutable; create a new prototype with parent instead"
            )
        metadata_file = proto_dir / METADATA_FILE
        if metadata_file.is_symlink():
            raise PrototypeError("prototype metadata must not be a symlink")
        parsed = loads(metadata_file.read_text(encoding="utf-8")) if metadata_file.exists() else {}
        data: dict[Any, Any] = dict(parsed)
        if display_name is not None:
            data[Keyword("display-name")] = display_name
        if description is not None:
            data[Keyword("description")] = description
        if parent is not None:
            data[Keyword("parent")] = Keyword(parent)
            data[Keyword("generation")] = parent_generation
        if proposal_note is not None:
            data[Keyword("proposal-note")] = proposal_note
        data.setdefault(Keyword("name"), Keyword(name))
        data.setdefault(Keyword("display-name"), name)
        data.setdefault(Keyword("trusted"), not staging)
        lessons_file = proto_dir / LESSONS_FILE
        if lessons is not None and lessons_file.is_symlink():
            raise PrototypeError("prototype lessons must not be a symlink")
        if lessons is not None:
            lessons_file.write_text(lessons, encoding="utf-8")
        metadata_file.write_text(dumps(data) + "\n", encoding="utf-8")

        logger.info(
            "prototype_updated",
            name=name,
            staging=staging,
            behavior_rewritten=False,
        )
        return _read_metadata(proto_dir)


def delete_prototype(name: str, tlon_paths: TlonPaths) -> None:
    p = tlon_paths
    _validate_name(name)
    library_root = p.prototypes_dir().resolve()
    target = (library_root / name).resolve()
    if target.parent != library_root:
        raise PrototypeError(f"prototype name '{name}' resolves outside the trusted library")
    if not _is_prototype_dir(target):
        raise PrototypeError(f"no prototype named '{name}' in the trusted library")
    shutil.rmtree(target)
    logger.info("prototype_deleted", name=name)
