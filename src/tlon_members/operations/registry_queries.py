from typing import TYPE_CHECKING, Any

from tlon_members.operations.registry import RegistryQueryPort

if TYPE_CHECKING:
    from tlon_members.agent_registry import AgentRegistry


class RegistryQueries(RegistryQueryPort):

    def __init__(self, registry: "AgentRegistry") -> None:
        self._registry = registry

    def is_sleeping(self, agent_id: Any) -> bool:
        if not isinstance(agent_id, str) or not agent_id:
            return False
        intent = self._registry._scheduling_intents.get(agent_id)
        return intent is not None and intent[0] == "sleep"

    def is_running(self, agent_id: Any) -> bool:
        return isinstance(agent_id, str) and self._registry.get_agent(agent_id) is not None

    def is_lazy(self, agent_id: Any) -> bool:
        if not isinstance(agent_id, str):
            return False
        return self._registry.is_lazy(agent_id)

    def member_roster(self) -> str:
        return "\n".join(
            f"{member['name']}（{member['id']}） — {member['address']}"
            for member in self._registry.list_members()
        )
