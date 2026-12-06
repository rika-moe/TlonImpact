"""Reject static import cycles between production modules and between root packages."""

import sys
import tomllib
from graphlib import CycleError, TopologicalSorter
from itertools import pairwise
from pathlib import Path

import grimp

Edge = tuple[str, str]


def report_cycles(label: str, edges: dict[Edge, Edge], graph: grimp.ImportGraph, src: Path) -> bool:
    """Print complete cycles, dropping one witnessed edge per pass to find further cycles."""
    remaining = sorted(edges)
    found = False
    while True:
        sorter: TopologicalSorter[str] = TopologicalSorter()
        for importer, imported in remaining:
            # CycleError follows predecessor -> successor. Orient it along the imports.
            sorter.add(imported, importer)
        try:
            sorter.prepare()
        except CycleError as error:
            cycle: list[str] = error.args[1]
        else:
            return found

        # Rotate to a stable starting module without changing the direction.
        start = cycle.index(min(cycle))
        cycle = cycle[start:-1] + cycle[: start + 1]
        found = True
        print(f"{label} cycle: {' -> '.join(cycle)}")
        for edge in pairwise(cycle):
            importer, imported = edges[edge]
            path = src.joinpath(*importer.split("."))
            file = path / "__init__.py" if path.is_dir() else path.with_suffix(".py")
            details = graph.get_import_details(importer=importer, imported=imported)
            detail = min(details, key=lambda entry: entry["line_number"])
            print(
                f"  {importer} -> {imported}  {file}:{detail['line_number']}  "
                f"{detail['line_contents'].strip()}"
            )
        remaining.remove((cycle[-2], cycle[-1]))


def main() -> int:
    with Path("pyproject.toml").open("rb") as config:
        roots = tomllib.load(config)["tool"]["importlinter"]["root_packages"]
    src = Path("src")
    sys.path.insert(0, str(src.resolve()))
    graph = grimp.build_graph(*roots, exclude_type_checking_imports=False, cache_dir=None)
    modules: dict[Edge, Edge] = {}
    packages: dict[Edge, Edge] = {}
    for importer in sorted(graph.modules):
        for imported in sorted(graph.find_modules_directly_imported_by(importer)):
            edge = importer, imported
            modules[edge] = edge
            source, target = importer.partition(".")[0], imported.partition(".")[0]
            if source != target:
                packages.setdefault((source, target), edge)

    module_cycles = report_cycles("Module", modules, graph, src)
    package_cycles = report_cycles("Package", packages, graph, src)
    if module_cycles or package_cycles:
        return 1
    print(f"No import cycles in {len(graph.modules)} modules or {len(roots)} root packages.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
