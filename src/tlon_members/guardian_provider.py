from tlon_foundation.logger import get_logger
from tlon_members.config import AgentConfig, AgentInfoProvider

logger = get_logger(__name__)

ADAM_MEMBER_ID = "adam"

_ADAM_CONFIG = AgentConfig(id=ADAM_MEMBER_ID, name="Adam")


class GuardianAgentInfoProvider(AgentInfoProvider):

    def __init__(self, delegate: AgentInfoProvider):
        self._delegate = delegate

    def get_config(self, agent_id: str) -> AgentConfig | None:
        if agent_id == ADAM_MEMBER_ID:
            return _ADAM_CONFIG
        return self._delegate.get_config(agent_id)

    def get_all_ids(self) -> set[str]:
        return self._delegate.get_all_ids()

    async def reload_agent(self, agent_id: str) -> bool:
        if agent_id == ADAM_MEMBER_ID:
            return False
        return await self._delegate.reload_agent(agent_id)

    def delete_agent(self, agent_id: str) -> None:
        if agent_id == ADAM_MEMBER_ID:
            raise NotImplementedError("the built-in guardian cannot be deleted")
        self._delegate.delete_agent(agent_id)
