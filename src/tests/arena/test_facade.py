from pathlib import Path
from typing import Any, cast

from tlon_arena.runner import ArenaRunner
from tlon_foundation.paths import TlonPaths
from tlon_foundation.settings import Settings
from tlon_server.application.arena import ArenaError, ArenaFacade, ArenaRun, RunStatus
from tlon_server.bootstrap import build_runtime


class _StubRunner:

    def __init__(self) -> None:
        self.started: list[dict[str, Any]] = []

    async def start_run(self, prototype_name: str, **kwargs: Any) -> ArenaRun:
        self.started.append({"prototype_name": prototype_name, **kwargs})
        return ArenaRun(
            run_id="r1",
            prototype_name=prototype_name,
            model=kwargs.get("model") or "m/x",
            params=kwargs.get("params"),
            corpus_limit=8,
            time_box_seconds=600.0,
            status=RunStatus.PREPARING,
        )

    def get_run(self, run_id: str) -> ArenaRun | None:
        return None

    def list_runs(self) -> list[ArenaRun]:
        return []


def test_facade_default_surfaces() -> None:
    assert ArenaError is not None and RunStatus is not None and ArenaRun is not None


async def test_facade_delegates_to_runner(tmp_path: Path) -> None:
    stub = _StubRunner()
    facade = ArenaFacade(
        tlon_paths=TlonPaths(home=tmp_path),
        runner=cast(ArenaRunner, stub),
    )
    run = await facade.start_run(
        "relay", model="m/x", params={"a": 1}, corpus_size=10, time_box_seconds=30.0
    )
    assert run.run_id == "r1"
    assert stub.started == [
        {
            "prototype_name": "relay",
            "model": "m/x",
            "params": {"a": 1},
            "corpus_size": 10,
            "time_box_seconds": 30.0,
        }
    ]
    assert facade.get_run("r1") is None
    assert facade.list_runs() == []


async def test_runtime_wires_arena_runner(tmp_path: Path) -> None:
    runtime = await build_runtime(TlonPaths(home=tmp_path), Settings.from_env())
    try:
        assert runtime.arena.list_runs() == []
    finally:
        await runtime.shutdown()
