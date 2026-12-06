import asyncio
import json
import os
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, NoReturn
from weakref import WeakValueDictionary

from tlon_foundation.identifiers import new_member_id
from tlon_foundation.logger import get_logger
from tlon_foundation.paths import TlonPaths
from tlon_mail.mail import HUMAN_ID_PREFIX
from tlon_mail.store import MailStore
from tlon_members.config import AgentConfig, yaml_save
from tlon_members.instantiate import instantiate
from tlon_members.lifecycle_service.ports import SpawnRejectedError
from tlon_prototypes.catalog import get_prototype_info
from tlon_prototypes.staging import ProgramValidator

logger = get_logger(__name__)


class SpawnManager:

    def __init__(
        self,
        tlon_paths: TlonPaths,
        validate: ProgramValidator,
        reload_agent: Callable[[str], Awaitable[bool]],
        max_activations: int,
        max_spawn_depth: int,
        run_spawn_quota: int,
    ) -> None:
        self._paths = tlon_paths
        self._validate = validate
        self._reload_agent = reload_agent
        self._max_activations = max_activations
        self._max_spawn_depth = max_spawn_depth
        self._run_spawn_quota = run_spawn_quota
        self._ledger_path: Path = tlon_paths.spawn_quota_ledger_file()
        self._run_locks: WeakValueDictionary[tuple[str, str], asyncio.Lock] = WeakValueDictionary()
        self._quota: dict[tuple[str, str], int] = self._load_ledger()

    def reset(self) -> None:
        self._quota.clear()

    def _load_ledger(self) -> dict[tuple[str, str], int]:
        path = self._ledger_path
        if not path.exists():
            return {}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            entries = raw.get("quota") if isinstance(raw, dict) else None
            if not isinstance(entries, list):
                raise ValueError("missing 'quota' list")
        except (OSError, ValueError) as e:
            logger.warning("spawn_quota_ledger_unreadable", file_path=str(path), error=str(e))
            return {}
        quota: dict[tuple[str, str], int] = {}
        for entry in entries:
            if (
                isinstance(entry, dict)
                and isinstance(entry.get("spawner"), str)
                and isinstance(entry.get("run"), str)
                and isinstance(entry.get("count"), int)
                and entry["count"] > 0
            ):
                quota[(entry["spawner"], entry["run"])] = entry["count"]
            else:
                logger.warning("spawn_quota_ledger_entry_skipped", entry=repr(entry))
        return quota

    def _save_ledger(self) -> None:
        entries = [
            {"spawner": spawner, "run": run, "count": count}
            for (spawner, run), count in sorted(self._quota.items())
        ]
        payload = json.dumps({"version": 1, "quota": entries}, ensure_ascii=False) + "\n"
        tmp_path = self._ledger_path.with_suffix(".tmp")
        try:
            self._ledger_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path.write_text(payload, encoding="utf-8")
            os.replace(tmp_path, self._ledger_path)
        except OSError as e:
            logger.error(
                "spawn_quota_ledger_save_failed", file_path=str(self._ledger_path), error=str(e)
            )

    async def create_member(
        self,
        prototype: str,
        name: str,
        spawner_id: str,
        run_id: str,
        params: dict[str, Any] | None,
        *,
        running_count: int,
        known_ids: list[str],
        spawner_config: AgentConfig | None,
    ) -> AgentConfig:
        if not isinstance(run_id, str) or not run_id.strip():
            self._reject_spawn(
                "invalid_run",
                spawner_id=spawner_id,
                run_id=run_id,
                prototype=prototype,
                detail="member spawn requires a nonempty program run identifier",
            )
        tlon_paths = self._paths

        info = get_prototype_info(prototype, tlon_paths)
        if info is not None and not info.trusted:
            self._reject_spawn(
                "untrusted_prototype",
                spawner_id=spawner_id,
                run_id=run_id,
                prototype=prototype,
                detail=f"prototype '{prototype}' is untrusted (staged, awaiting approval)",
            )

        if running_count >= self._max_activations:
            self._reject_spawn(
                "max_activations",
                spawner_id=spawner_id,
                run_id=run_id,
                prototype=prototype,
                detail=f"running agents {running_count} >= cap {self._max_activations}",
            )

        spawner_depth = spawner_config.spawn_depth if spawner_config else 0
        depth = spawner_depth + 1
        if depth > self._max_spawn_depth:
            self._reject_spawn(
                "max_spawn_depth",
                spawner_id=spawner_id,
                run_id=run_id,
                prototype=prototype,
                detail=f"depth {depth} > cap {self._max_spawn_depth}",
            )

        quota_key = (spawner_id, run_id)
        # Concurrent requests for one run share a lock until its last waiter finishes.
        lock = self._run_locks.setdefault(quota_key, asyncio.Lock())
        async with lock:
            used = self._quota.get(quota_key, 0)
            if used >= self._run_spawn_quota:
                self._reject_spawn(
                    "run_quota",
                    spawner_id=spawner_id,
                    run_id=run_id,
                    prototype=prototype,
                    detail=f"quota {self._run_spawn_quota} per run exhausted",
                )

            occupied = {
                value.removeprefix(HUMAN_ID_PREFIX).casefold()
                for value in MailStore(tlon_paths.mail_database_file()).known_human_ids()
            }
            occupied.update(value.casefold() for value in known_ids)
            while True:
                agent_id = new_member_id()
                if (
                    agent_id.casefold() not in occupied
                    and not tlon_paths.agent_config_dir(agent_id).exists()
                ):
                    break

            parent_model = (
                spawner_config.llm.model_name
                if spawner_config is not None and spawner_config.llm is not None
                else None
            )
            config = instantiate(
                prototype,
                agent_id,
                name,
                model=parent_model or "",
                validate=self._validate,
                params=params,
                tlon_paths=tlon_paths,
            )

            config.spawned_by = spawner_id
            config.spawn_depth = depth
            yaml_save(config, tlon_paths.tlon_home())

            if not await self._reload_agent(agent_id):
                self._reject_spawn(
                    "config_reload_failed",
                    spawner_id=spawner_id,
                    run_id=run_id,
                    prototype=prototype,
                    detail=f"provider could not load new config for '{agent_id}'",
                )

            self._quota[quota_key] = used + 1
            self._save_ledger()
            return config

    def _reject_spawn(
        self,
        reason: str,
        *,
        spawner_id: str,
        run_id: str,
        prototype: str,
        detail: str,
    ) -> NoReturn:
        logger.warning(
            "spawn_rejected",
            reason=reason,
            spawner_id=spawner_id,
            run_id=run_id,
            prototype=prototype,
            detail=detail,
        )
        raise SpawnRejectedError(reason, f"spawn rejected ({reason}): {detail}")
