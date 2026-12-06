import asyncio
import json
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from tlon_foundation.paths import TlonPaths
from tlon_members.program_history import program_events
from tlon_members.program_store import ProgramStore


def _completion_time(timestamp: str | None) -> float:
    return datetime.fromisoformat(timestamp).timestamp() if timestamp else float("-inf")


class RunJournal:

    def __init__(
        self, agent_id: str, tlon_paths: TlonPaths, *, program_store: ProgramStore | None = None
    ) -> None:
        self._agent_id = agent_id
        self._program_store = program_store
        self._program_database = tlon_paths.agent_program_database_file(agent_id)

    async def derive_context(self, run_id: str) -> list[dict[str, Any]]:
        context: list[dict[str, Any]] = []
        for event in await self.read_events(run_id):
            event_type = event.get("type")
            if event_type == "run/start":
                context = list(event.get("context") or [])
            elif event_type == "context/append":
                context.extend(event.get("messages") or [])
            elif event_type == "context/compact":
                context = list(event.get("context") or [])
        return context

    async def end_reason(self, run_id: str) -> str | None:
        events = await self.read_events(run_id)
        return next((str(e["reason"]) for e in events if e["type"] == "run/end"), None)

    async def list_completed(self, started_after: datetime | None = None) -> list[str]:
        records = await asyncio.to_thread(self._program_metadata)
        completed = [
            (record["run_id"], record["ended_at"])
            for record in records
            if (record["completed"] or record["error"] is not None)
            and (
                started_after is None
                or record["ended_at"] is None
                or datetime.fromisoformat(record["ended_at"]) > started_after
            )
        ]
        return [
            source_id
            for source_id, _ in sorted(
                completed, key=lambda item: (_completion_time(item[1]), item[0])
            )
        ]

    async def count_completed(self, started_after: datetime | None = None) -> int:
        return len(await self.list_completed(started_after))

    async def latest_completed(self) -> str | None:
        candidates: list[tuple[str, str]] = []
        for record in await asyncio.to_thread(self._program_metadata):
            if record["completed"] or record["error"] is not None:
                candidates.append((record["ended_at"] or "", record["run_id"]))
        return (
            max(candidates, key=lambda item: (_completion_time(item[0]), item[1]))[1]
            if candidates
            else None
        )

    async def list_pending(self) -> list[str]:
        entries = await asyncio.to_thread(self._program_metadata)
        return sorted(
            [
                record["run_id"]
                for record in entries
                if not record["completed"] and record["error"] is None
            ]
        )

    async def read_events(self, run_id: str) -> list[dict[str, Any]]:
        records = await asyncio.to_thread(self._program_history, run_id)
        return next(
            (program_events(r, self._agent_id) for r in records if r["run"].run_id == run_id),
            [],
        )

    def _program_metadata(self) -> list[dict[str, Any]]:
        if self._program_store is None:
            if not self._program_database.exists():
                return []
            self._program_store = ProgramStore(self._program_database)
        return self._program_store.entry_metadata()

    def _program_history(
        self, run_id: str | None = None, *, include_invocations: bool = True
    ) -> list[dict[str, Any]]:
        if self._program_store is None:
            if not self._program_database.exists():
                return []
            self._program_store = ProgramStore(self._program_database)
        return self._program_store.entry_history(run_id, include_invocations=include_invocations)

    async def export_jsonl(self, directory: Path) -> None:
        records = await asyncio.to_thread(self._program_history)

        def export() -> None:
            for record in records:
                source_id = record["run"].run_id
                directory.mkdir(parents=True, exist_ok=True)
                destination = directory / (quote(source_id, safe="") + ".jsonl")
                destination.write_text(
                    "".join(
                        json.dumps(e, ensure_ascii=False) + "\n"
                        for e in program_events(record, self._agent_id)
                    ),
                    encoding="utf-8",
                )

        await asyncio.to_thread(export)
