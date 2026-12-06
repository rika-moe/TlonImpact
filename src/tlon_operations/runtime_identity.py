import hashlib
import json
import sys
from collections.abc import Iterable
from functools import lru_cache
from importlib import metadata
from pathlib import Path

from tlon_operations._locked_dependencies import LOCK_DIGEST


def build_identity(
    code_roots: Iterable[Path], lock_digest: str, distributions: Iterable[tuple[str, str]]
) -> str:
    digest = hashlib.sha256()
    for root in sorted(code_roots, key=lambda path: path.name):
        for source in sorted(root.rglob("*.py")):
            digest.update(root.name.encode() + b"/" + source.relative_to(root).as_posix().encode())
            digest.update(b"\0" + source.read_bytes() + b"\0")
    environment = {
        "lock": lock_digest,
        "python": list(sys.version_info[:3]),
        "implementation": sys.implementation.name,
        "dependencies": sorted(set(distributions)),
    }
    digest.update(json.dumps(environment, sort_keys=True, separators=(",", ":")).encode())
    return digest.hexdigest()


@lru_cache(maxsize=1)
def runtime_identity() -> str:
    source_root = Path(__file__).resolve().parent.parent
    roots = [
        source_root / name
        for name in (
            "tlon",
            "tlon_gitea",
            "tlon_arena",
            "tlon_server",
            "tlon_foundation",
            "tlon_operations",
            "tlon_mail",
            "tlon_members",
            "tlon_prototypes",
            "tlon_sandbox",
            "tlosure",
        )
    ]
    installed = (
        (distribution.metadata["Name"].lower().replace("_", "-"), distribution.version)
        for distribution in metadata.distributions()
    )
    return build_identity(roots, LOCK_DIGEST, installed)
