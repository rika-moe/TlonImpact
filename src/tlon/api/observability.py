import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from tlon_foundation.metrics import MetricsService
from tlon_foundation.tracing.trace_store import FileTraceStore, TraceRecord

_LOG_LEVELS = ("debug", "info", "warning", "error", "critical")


def _recent_log_files(logs_dir: Path, days: int = 2) -> list[Path]:
    files = []
    for offset in range(days - 1, -1, -1):
        day = date.today() - timedelta(days=offset)
        f = logs_dir / f"server-{day:%Y-%m-%d}.jsonl"
        if f.exists():
            files.append(f)
    return files


def _read_log_entries(logs_dir: Path) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for file in _recent_log_files(logs_dir):
        with file.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(entry, dict):
                    entries.append(entry)
    return entries


class ObservabilityFacade:

    def __init__(
        self,
        *,
        trace_store: FileTraceStore,
        metrics_service: MetricsService,
        logs_dir: Path,
    ):
        self._trace_store = trace_store
        self._metrics_service = metrics_service
        self._logs_dir = logs_dir

    async def list_traces(
        self, *, limit: int = 100, source: str | None = None
    ) -> list[TraceRecord]:
        return await self._trace_store.list_traces(limit=limit, source=source)

    async def get_trace(self, trace_id: str) -> TraceRecord | None:
        return await self._trace_store.get_trace(trace_id)

    def metrics_snapshot(self) -> dict[str, Any]:
        return self._metrics_service.snapshot()

    def read_logs(
        self,
        *,
        agent_id: str | None = None,
        trace_id: str | None = None,
        level: str | None = None,
        before: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        entries = _read_log_entries(self._logs_dir)

        min_level = None
        if level:
            level = level.lower()
            if level in _LOG_LEVELS:
                min_level = _LOG_LEVELS.index(level)

        result = []
        for entry in entries:
            if agent_id is not None and entry.get("agent_id") != agent_id:
                continue
            if trace_id is not None and entry.get("trace_id") != trace_id:
                continue
            if min_level is not None:
                entry_level = str(entry.get("level", "")).lower()
                if entry_level not in _LOG_LEVELS or _LOG_LEVELS.index(entry_level) < min_level:
                    continue
            if before is not None and str(entry.get("timestamp", "")) >= before:
                continue
            result.append(entry)
        return result[-limit:]
