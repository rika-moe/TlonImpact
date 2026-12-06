import asyncio
import json
from collections import OrderedDict
from pathlib import Path
from typing import Any

import aiofiles

from tlon_foundation.logger import get_logger
from tlon_foundation.paths import TlonPaths
from tlon_members.config import yaml_load_all

logger = get_logger(__name__)

_LOCKS_CAP = 4096

_LOCKS: OrderedDict[Path, asyncio.Lock] = OrderedDict()


def _lock_for(path: Path) -> asyncio.Lock:
    lock = _LOCKS.get(path)
    if lock is not None:
        _LOCKS.move_to_end(path)
        return lock
    lock = asyncio.Lock()
    _LOCKS[path] = lock
    if len(_LOCKS) > _LOCKS_CAP:
        for candidate_path, candidate in _LOCKS.items():
            if candidate_path == path:
                continue
            if not candidate.locked():
                del _LOCKS[candidate_path]
                break
    return lock


class LedgerWriter:

    def __init__(self, path: Path):
        self._path = path

    @property
    def path(self) -> Path:
        return self._path

    async def append(self, record: dict[str, Any]) -> None:
        async with _lock_for(self._path):
            self._path.parent.mkdir(parents=True, exist_ok=True)
            async with aiofiles.open(self._path, "a", encoding="utf-8") as f:
                await f.write(json.dumps(record, ensure_ascii=False) + "\n")


async def read_ledger(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        async with aiofiles.open(path, encoding="utf-8") as f:
            content = await f.read()
    except Exception as e:
        logger.error("ledger_read_failed", file_path=str(path), error=str(e))
        return []

    records: list[dict[str, Any]] = []
    for line_num, line in enumerate(content.splitlines()):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
            if isinstance(record, dict):
                records.append(record)
        except json.JSONDecodeError as e:
            logger.warning(
                "ledger_parse_failed",
                file_path=str(path),
                line_number=line_num,
                error=str(e),
            )
    return records


def _int_field(record: dict[str, Any], field: str) -> int:
    value = record.get(field)
    return value if isinstance(value, int) else 0


def _new_summary() -> dict[str, Any]:
    return {
        "calls": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "duration_ms": 0,
        "cpu_ms": 0,
    }


def _fold(summary: dict[str, Any], record: dict[str, Any]) -> None:
    prompt = _int_field(record, "prompt_tokens")
    completion = _int_field(record, "completion_tokens")
    summary["calls"] += 1
    summary["prompt_tokens"] += prompt
    summary["completion_tokens"] += completion
    summary["total_tokens"] += prompt + completion
    summary["duration_ms"] += _int_field(record, "duration_ms")
    summary["cpu_ms"] += _int_field(record, "cpu_ms")


async def collect_agent_ledger(agent_id: str, *, tlon_paths: TlonPaths) -> dict[str, Any]:
    records = await read_ledger(tlon_paths.agent_ledger_file(agent_id))
    summary = _new_summary()
    by_purpose: dict[str, dict[str, Any]] = {}
    by_model: dict[str, dict[str, Any]] = {}
    for record in records:
        if record.get("event") != "llm_call":
            continue
        _fold(summary, record)
        purpose = str(record.get("purpose") or "unknown")
        _fold(by_purpose.setdefault(purpose, _new_summary()), record)
        model = str(record.get("model") or "unknown")
        _fold(by_model.setdefault(model, _new_summary()), record)
    return {
        "agent_id": agent_id,
        **summary,
        "by_purpose": by_purpose,
        "by_model": by_model,
    }


async def collect_lineage_ledgers(*, tlon_paths: TlonPaths) -> dict[str, Any]:
    configs = yaml_load_all(tlon_paths.tlon_home())
    lineages: dict[str, dict[str, Any]] = {}
    for agent_id, config in configs.items():
        key = config.prototype or "manual"
        lineage = lineages.setdefault(
            key,
            {"prototype": config.prototype, "members": [], **_new_summary(), "by_model": {}},
        )
        summary = await collect_agent_ledger(agent_id, tlon_paths=tlon_paths)
        lineage["members"].append(agent_id)
        for field in _new_summary():
            lineage[field] += summary[field]
        for model, bucket in summary["by_model"].items():
            merged = lineage["by_model"].setdefault(model, _new_summary())
            for field in _new_summary():
                merged[field] += bucket[field]
    return lineages
