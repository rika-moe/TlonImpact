from collections.abc import Collection
from typing import Any

from tlon.agents.agent_registry import AgentRegistry
from tlon.agents.prototypes.instantiate import instantiate
from tlon.base.config import AgentConfig
from tlon.evolution.ports import PrototypeError
from tlon.lifecycle.ports import StopRejectedError
from tlon.organization.mail.mail import HUMAN_ID_PREFIX
from tlon.organization.mail.store import MailStore
from tlon.organization.messaging.member_info import MemberInfo
from tlon_foundation.identifiers import new_member_id
from tlon_foundation.paths import TlonPaths

__all__ = [
    "MembersFacade",
    "MemberInfo",
    "PrototypeError",
    "StopRejectedError",
]

_PERSONA_FILES = (
    ("identity", "IDENTITY.md"),
    ("profile", "SOUL.md"),
    ("behavior", "RULES.md"),
)


def _write_persona_files(tlon_paths: TlonPaths, agent_id: str, persona: dict[str, str]) -> None:
    config_dir = tlon_paths.agent_config_dir(agent_id)
    config_dir.mkdir(parents=True, exist_ok=True)
    for field, filename in _PERSONA_FILES:
        if field in persona:
            (config_dir / filename).write_text(persona[field], encoding="utf-8")


class MembersFacade:

    def __init__(self, *, agent_registry: AgentRegistry, tlon_paths: TlonPaths):
        self._registry = agent_registry
        self._paths = tlon_paths


    async def get_all_agent_status(self) -> list[dict[str, Any]]:
        return await self._registry.get_all_agent_status()

    def get_config(self, agent_id: str) -> AgentConfig | None:
        return self._registry.get_config(agent_id)

    async def get_status(self, agent_id: str) -> dict[str, Any] | None:
        return await self._registry.get_agent_status(agent_id)

    async def get_state(self, agent_id: str) -> str | None:
        status = await self.get_status(agent_id)
        return status["state"] if status is not None else None

    def list_ids(self) -> list[str]:
        return self._registry.get_all_ids()


    def list_agent_members(self) -> list[MemberInfo]:
        members: list[MemberInfo] = []
        for agent_id in self._registry.get_all_ids():
            config = self._registry.get_config(agent_id)
            if config:
                members.append(MemberInfo(id=agent_id, name=config.name, type="agent", metadata={}))
        return members

    def get_agent_member(self, agent_id: str) -> MemberInfo | None:
        config = self._registry.get_config(agent_id)
        if config is None:
            return None
        return MemberInfo(id=agent_id, name=config.name, type="agent", metadata={})


    async def adopt(self, agent_id: str) -> str:
        return await self._registry.adopt_agent(agent_id)

    async def terminate(self, agent_id: str, stopped_by: str) -> bool:
        return await self._registry.stop_member(agent_id, stopped_by=stopped_by, when_idle=True)

    async def wake(self, agent_id: str) -> bool:
        return await self._registry.wake_member(agent_id)

    async def wait(self, agent_id: str) -> bool:
        return await self._registry.wait_member(agent_id)

    async def sleep(self, agent_id: str, wake_at: str) -> bool:
        return await self._registry.sleep_member(agent_id, wake_at)

    async def remove(self, agent_id: str, removed_by: str) -> bool:
        return await self._registry.remove_member(agent_id, removed_by=removed_by)


    def create(
        self,
        prototype: str,
        name: str,
        model: str,
        *,
        params: dict[str, Any] | None = None,
        persona: dict[str, str] | None = None,
        reserved_ids: Collection[str] = (),
    ) -> AgentConfig:
        occupied = {value.casefold() for value in reserved_ids}
        occupied.update(
            value.removeprefix(HUMAN_ID_PREFIX).casefold()
            for value in MailStore(self._paths.mail_database_file()).known_human_ids()
        )
        occupied.update(value.casefold() for value in self._registry.get_all_ids())
        while True:
            agent_id = new_member_id()
            if (
                agent_id.casefold() not in occupied
                and not self._paths.agent_config_dir(agent_id).exists()
            ):
                break
        cfg = instantiate(
            prototype,
            agent_id,
            name,
            model=model,
            params=params,
            tlon_paths=self._paths,
        )
        if persona:
            _write_persona_files(self._paths, cfg.id, persona)
        return cfg

    def read_persona(self, agent_id: str) -> dict[str, str]:
        config_dir = self._paths.agent_config_dir(agent_id)
        persona: dict[str, str] = {}
        for field, filename in _PERSONA_FILES:
            try:
                persona[field] = (config_dir / filename).read_text(encoding="utf-8")
            except FileNotFoundError:
                persona[field] = ""
        return persona

    def write_persona(self, agent_id: str, persona: dict[str, str]) -> None:
        _write_persona_files(self._paths, agent_id, persona)
