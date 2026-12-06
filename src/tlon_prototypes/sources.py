import hashlib
import json
from pathlib import Path

from tlon_prototypes.member_spec import MemberSpecValidationError


def read_module_sources(directory: Path) -> dict[str, str]:
    if directory.is_symlink():
        raise MemberSpecValidationError("module directory must not be a symlink")
    if not directory.exists():
        return {}
    if not directory.is_dir():
        raise MemberSpecValidationError("modules must be a directory")
    sources: dict[str, str] = {}
    for path in sorted(directory.rglob("*")):
        if path.is_symlink():
            raise MemberSpecValidationError("module package cannot contain symlinks")
        if path.is_dir():
            continue
        if not path.is_file() or path.suffix != ".tlon":
            raise MemberSpecValidationError(f"unexpected module file: {path.name}")
        sources[path.relative_to(directory).as_posix()] = path.read_text(encoding="utf-8")
    return sources


def program_digest(behavior: str, modules: dict[str, str]) -> str:
    encoded = json.dumps([behavior, modules], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()
