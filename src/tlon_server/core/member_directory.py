from tlon_foundation.logger import get_logger
from tlon_server.application.events import EventsFacade
from tlon_server.application.members import MemberInfo, MembersFacade

logger = get_logger(__name__)


class MemberDirectory:

    def __init__(
        self,
        *,
        members: MembersFacade,
        events: EventsFacade,
    ):
        self._members = members
        self._events = events

        logger.info("member_directory_initialized")

    def list_all(self) -> list[MemberInfo]:
        members: list[MemberInfo] = []
        members.extend(self.list_agents())
        members.extend(self.list_humans())
        return members

    def list_agents(self) -> list[MemberInfo]:
        return self._members.list_agent_members()

    def list_humans(self) -> list[MemberInfo]:
        return self._events.list_online_humans()

    def get_member(self, member_id: str) -> MemberInfo | None:
        human = self._events.get_online_human(member_id.removeprefix("human:"))
        if human is not None and human.id == member_id:
            return human

        return self._members.get_agent_member(member_id)

    def get_member_names(self) -> list[str]:
        return [m.name for m in self.list_all()]

    def count_agents(self) -> int:
        return len(self._members.list_ids())

    def count_humans(self) -> int:
        return len(self._events.list_online_humans())

    def count_all(self) -> int:
        return self.count_agents() + self.count_humans()
