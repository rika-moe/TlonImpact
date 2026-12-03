from typing import Any, Protocol

from tlon.base.config import AgentConfig
from tlon.organization.mail.resolver import MemberAddress


class SpawnRejectedError(ValueError):

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


class StopRejectedError(ValueError):

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


class MemberDirectory(Protocol):

    def list_members(self) -> list[MemberAddress]: ...


class AgentLifecycle(Protocol):

    async def spawn_member(
        self,
        prototype: str,
        name: str,
        spawner_id: str,
        run_id: str,
        params: dict[str, Any] | None = None,
    ) -> AgentConfig: ...


class SelfStateReader(Protocol):

    async def get_agent_status(self, agent_id: str) -> dict[str, Any] | None: ...
