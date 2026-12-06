from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tlon_foundation.logger import get_logger
from tlon_foundation.paths import TlonPaths
from tlon_prototypes.behavior_template import ParameterSpec, analyze
from tlon_prototypes.ports import PrototypeError
from tlosure.edn import loads

logger = get_logger(__name__)

PROTOTYPE_PACKAGE = "tlon_prototypes.builtin"
METADATA_FILE = "prototype.tlon"
BEHAVIOR_FILE = "behavior.tlon"
LESSONS_FILE = "LESSONS.md"
REVIEWS_FILE = "REVIEW.md"


@dataclass(frozen=True)
class PrototypeInfo:

    name: str
    display_name: str
    description: str
    trusted: bool = True
    author: str | None = None
    parent: str | None = None
    generation: int = 1
    proposal_note: str | None = None
    parameters: tuple[ParameterSpec, ...] = ()

    @property
    def has_parameters(self) -> bool:
        return bool(self.parameters)


def _is_prototype_dir(proto_dir: Path) -> bool:
    return (
        not proto_dir.is_symlink()
        and not any(
            (proto_dir / name).is_symlink()
            for name in (BEHAVIOR_FILE, METADATA_FILE, LESSONS_FILE, REVIEWS_FILE)
        )
        and (proto_dir / BEHAVIOR_FILE).is_file()
    )


def _find_prototype_dir(name: str, p: TlonPaths) -> Path | None:
    for root in (p.prototypes_dir(), p.prototypes_staging_dir()):
        proto_dir = root / name
        if _is_prototype_dir(proto_dir):
            return proto_dir
    return None


def _validate_name(name: str) -> None:
    if not name or not name.replace("-", "").replace("_", "").isalnum():
        raise PrototypeError(
            f"invalid prototype name {name!r}: only letters, digits, '-' and '_' allowed"
        )


def _resolve_parent_generation(parent: str, p: TlonPaths) -> int:
    _validate_name(parent)
    parent_dir = _find_prototype_dir(parent, p)
    if parent_dir is None:
        raise PrototypeError(f"parent prototype '{parent}' not found")
    return _read_metadata(parent_dir).generation + 1


def _read_parameters(proto_dir: Any) -> tuple[ParameterSpec, ...]:
    behavior_file = proto_dir / BEHAVIOR_FILE
    if not behavior_file.exists():
        return ()
    try:
        from tlon_prototypes.sources import read_module_sources

        return analyze(
            behavior_file.read_text(encoding="utf-8"), read_module_sources(proto_dir / "modules")
        ).parameters
    except Exception as e:
        logger.warning("prototype_parameters_unreadable", path=str(behavior_file), error=str(e))
        return ()


def _read_metadata(proto_dir: Any) -> PrototypeInfo:
    name = proto_dir.name
    parameters = _read_parameters(proto_dir)
    metadata_file = proto_dir / METADATA_FILE
    if not metadata_file.exists():
        return PrototypeInfo(
            name=name,
            display_name=name,
            description="",
            parameters=parameters,
        )
    try:
        data = loads(metadata_file.read_text(encoding="utf-8"))
        author = data.get("author")
        parent = data.get("parent")
        note = data.get("proposal-note")
        generation = data.get("generation")
        return PrototypeInfo(
            name=str(data.get("name") or name),
            display_name=str(data.get("display-name") or data.get("display_name") or name),
            description=str(data.get("description") or ""),
            trusted=bool(data.get("trusted", True)),
            author=str(author) if author else None,
            parent=str(parent) if parent else None,
            generation=generation
            if isinstance(generation, int) and not isinstance(generation, bool)
            else 1,
            proposal_note=str(note) if note else None,
            parameters=parameters,
        )
    except Exception as e:
        logger.warning("prototype_metadata_invalid", path=str(metadata_file), error=str(e))
        return PrototypeInfo(name=name, display_name=name, description="")


def _validate_display_name(display_name: str) -> None:
    if not isinstance(display_name, str) or not display_name.strip():
        raise PrototypeError("display_name must be a non-empty behavior label")
