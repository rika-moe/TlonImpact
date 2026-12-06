import difflib
from pathlib import Path
from typing import Any

from tlon.agents.program_package import read_module_sources
from tlon.agents.prototypes.info import (
    BEHAVIOR_FILE,
    _find_prototype_dir,
    _read_metadata,
    _validate_name,
)
from tlon.evolution.ports import PrototypeError
from tlon_foundation.paths import TlonPaths

_MAX_LINEAGE_DEPTH = 32


def get_prototype_lineage(name: str, tlon_paths: TlonPaths) -> list[dict[str, Any]]:
    p = tlon_paths
    _validate_name(name)
    proto_dir = _find_prototype_dir(name, p)
    if proto_dir is None:
        raise PrototypeError(f"no prototype named '{name}'")

    chain: list[dict[str, Any]] = []
    visited: set[str] = set()
    current: Path | None = proto_dir
    while current is not None:
        info = _read_metadata(current)
        entry: dict[str, Any] = {
            "name": info.name,
            "generation": info.generation,
            "author": info.author,
            "proposal_note": info.proposal_note,
            "trusted": info.trusted,
            "parent": info.parent,
            "broken": False,
            "_sources": {
                BEHAVIOR_FILE: (current / BEHAVIOR_FILE).read_text(encoding="utf-8"),
                **{
                    f"modules/{path}": source
                    for path, source in read_module_sources(current / "modules").items()
                },
            },
        }
        chain.append(entry)
        visited.add(info.name)
        if info.parent is None:
            break
        if info.parent in visited or len(chain) >= _MAX_LINEAGE_DEPTH:
            entry["broken"] = True
            break
        current = _find_prototype_dir(info.parent, p)
        if current is None:
            entry["broken"] = True
    chain.reverse()

    for i, entry in enumerate(chain):
        if i == 0:
            entry["diff_from_parent"] = None
        else:
            previous = chain[i - 1]
            entry["diff_from_parent"] = "".join(
                "".join(
                    difflib.unified_diff(
                        previous["_sources"].get(path, "").splitlines(keepends=True),
                        entry["_sources"].get(path, "").splitlines(keepends=True),
                        fromfile=f"{previous['name']}/{path}"
                        if path in previous["_sources"]
                        else "/dev/null",
                        tofile=f"{entry['name']}/{path}"
                        if path in entry["_sources"]
                        else "/dev/null",
                    )
                )
                for path in sorted(set(previous["_sources"]) | set(entry["_sources"]))
            )
    for entry in chain:
        del entry["_sources"]
    return chain
