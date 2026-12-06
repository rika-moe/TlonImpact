import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from tlon.arena.runner import ArenaError, ArenaRun, ArenaRunner, RunStatus
from tlon_foundation.logger import get_logger
from tlon_foundation.paths import TlonPaths
from tlon_foundation.settings import Settings

__all__ = ["ArenaError", "ArenaFacade", "ArenaRun", "RunStatus"]

logger = get_logger(__name__)


def _default_runner(tlon_paths: TlonPaths, settings: Settings) -> ArenaRunner:
    from tlon.api.bootstrap import build_runtime

    return ArenaRunner(
        tlon_paths=tlon_paths,
        runtime_factory=lambda arena_paths: build_runtime(arena_paths, settings),
        settings=settings,
    )


class ArenaFacade:

    def __init__(
        self,
        *,
        tlon_paths: TlonPaths,
        settings: Settings,
        runner_factory: Callable[[TlonPaths], ArenaRunner] | None = None,
    ):
        factory = runner_factory or (
            lambda paths: _default_runner(paths, settings)
        )
        self._paths = tlon_paths
        self._runner = factory(tlon_paths)

    async def start_run(
        self,
        prototype_name: str,
        *,
        model: str | None = None,
        params: dict[str, Any] | None = None,
        corpus_size: int | None = None,
        time_box_seconds: float | None = None,
    ) -> ArenaRun:
        return await self._runner.start_run(
            prototype_name,
            model=model,
            params=params,
            corpus_size=corpus_size,
            time_box_seconds=time_box_seconds,
        )

    def get_run(self, run_id: str) -> ArenaRun | None:
        return self._runner.get_run(run_id)

    def list_runs(self) -> list[ArenaRun]:
        return self._runner.list_runs()


    def _archive_root(self, prototype_name: str) -> Path:
        return self._paths.prototypes_staging_dir() / prototype_name / "arena"

    def get_report(self, prototype_name: str, run_id: str) -> dict[str, Any] | None:
        archive_dir = self._archive_root(prototype_name) / run_id
        report_file = archive_dir / "report.json"
        if not report_file.is_file():
            return None
        try:
            report = json.loads(report_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            logger.warning("arena_report_read_failed", file_path=str(report_file), error=str(e))
            return None
        if not isinstance(report, dict):
            return None
        md_file = archive_dir / "ARENA.md"
        arena_md = md_file.read_text(encoding="utf-8") if md_file.is_file() else ""
        return {"report": report, "arena_md": arena_md}

    def latest_report(self, prototype_name: str) -> dict[str, Any] | None:
        arena_root = self._archive_root(prototype_name)
        if not arena_root.is_dir():
            return None
        run_dirs = sorted(d.name for d in arena_root.iterdir() if d.is_dir())
        if not run_dirs:
            return None
        run_dir = arena_root / run_dirs[-1]
        report_file = run_dir / "report.json"
        if not report_file.is_file():
            return None
        try:
            report = json.loads(report_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            logger.warning("arena_report_read_failed", file_path=str(report_file), error=str(e))
            return None
        if not isinstance(report, dict):
            return None
        latest_run: dict[str, Any] | None = None
        run_file = run_dir / "run.json"
        if run_file.is_file():
            try:
                parsed = json.loads(run_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as e:
                logger.warning("arena_run_json_read_failed", file_path=str(run_file), error=str(e))
            else:
                if isinstance(parsed, dict):
                    latest_run = parsed
        red_flags = report.get("red_flags")
        return {
            "latest_run": latest_run,
            "red_flags": red_flags if isinstance(red_flags, list) else [],
        }
