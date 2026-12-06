import json
import os
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, NoReturn

from tlon_foundation.events.event import Event, EventType
from tlon_foundation.identifiers import new_member_id
from tlon_foundation.logger import get_logger
from tlon_mail.mail import HUMAN_ID_PREFIX
from tlon_mail.store import MailStore
from tlon_members.config import AgentConfig, yaml_save
from tlon_members.instantiate import instantiate
from tlon_members.lifecycle_service.ports import SpawnRejectedError
from tlon_members.program_package import compile_program
from tlon_prototypes.catalog import get_prototype_info

if TYPE_CHECKING:
    from tlon_members.agent_registry import AgentRegistry

logger = get_logger(__name__)


class SpawnManager:

    def __init__(
        self,
        registry: "AgentRegistry",
        max_activations: int,
        max_spawn_depth: int,
        run_spawn_quota: int,
    ) -> None:
        self._registry = registry
        self._max_activations = max_activations
        self._max_spawn_depth = max_spawn_depth
        self._run_spawn_quota = run_spawn_quota
        self._ledger_path: Path = registry._paths.spawn_quota_ledger_file()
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

    async def spawn_member(
        self,
        prototype: str,
        name: str,
        spawner_id: str,
        run_id: str,
        params: dict[str, Any] | None = None,
    ) -> AgentConfig:
        if not isinstance(run_id, str) or not run_id.strip():
            self._reject_spawn(
                "invalid_run",
                spawner_id=spawner_id,
                run_id=run_id,
                prototype=prototype,
                detail="member spawn requires a nonempty program run identifier",
            )
        registry = self._registry
        tlon_paths = registry._paths

        info = get_prototype_info(prototype, tlon_paths)
        if info is not None and not info.trusted:
            self._reject_spawn(
                "untrusted_prototype",
                spawner_id=spawner_id,
                run_id=run_id,
                prototype=prototype,
                detail=f"prototype '{prototype}' is untrusted (staged, awaiting approval)",
            )

        if len(registry._agents) >= self._max_activations:
            self._reject_spawn(
                "max_activations",
                spawner_id=spawner_id,
                run_id=run_id,
                prototype=prototype,
                detail=f"running agents {len(registry._agents)} >= cap {self._max_activations}",
            )

        spawner_config = registry._agent_info.get_config(spawner_id)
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
        occupied.update(value.casefold() for value in registry.get_all_ids())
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
            validate=partial(compile_program, builtins=registry._host_builtins),
            params=params,
            tlon_paths=tlon_paths,
        )

        config.spawned_by = spawner_id
        config.spawn_depth = depth
        yaml_save(config, tlon_paths.tlon_home())

        if not await registry._agent_info.reload_agent(agent_id):
            self._reject_spawn(
                "config_reload_failed",
                spawner_id=spawner_id,
                run_id=run_id,
                prototype=prototype,
                detail=f"provider could not load new config for '{agent_id}'",
            )

        self._quota[quota_key] = used + 1
        self._save_ledger()
        registry.register(agent_id)
        agent = await registry._start_agent(agent_id)

        logger.info(
            "agent_spawned",
            agent_id=agent_id,
            agent_name=name,
            prototype=prototype,
            spawner_id=spawner_id,
            spawn_depth=depth,
            started=agent is not None,
        )
        await registry.event_bus.publish(
            Event(
                type=EventType.AGENT_SPAWNED,
                payload={
                    "agent_id": agent_id,
                    "name": name,
                    "prototype": prototype,
                    "spawner_id": spawner_id,
                    "spawn_depth": depth,
                    "started": agent is not None,
                },
                source="agent_registry",
            )
        )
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

    async def adopt_agent(self, agent_id: str) -> str:
        registry = self._registry
        if agent_id in registry._agents or agent_id in registry._registered_ids:
            await registry._agent_info.reload_agent(agent_id)
            registry._profiles.pop(agent_id, None)
            result = "already-known"
        elif not await registry._agent_info.reload_agent(agent_id):
            result = "config-not-found"
        else:
            registry.register(agent_id)
            registry._profiles.pop(agent_id, None)
            config = registry._agent_info.get_config(agent_id)
            if config is not None and registry.is_lazy(agent_id):
                result = "registered-lazy"
            else:
                agent = await registry._start_agent(agent_id)
                result = "started" if agent is not None else "start-failed"

        logger.info("agent_adopted", agent_id=agent_id, result=result)
        return result
