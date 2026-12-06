from collections.abc import Callable
from typing import Protocol, TypedDict

from tlon_foundation.logger import get_logger
from tlon_foundation.paths import TlonPaths
from tlon_mail.mail import (
    HUMAN_ID_PREFIX,
    POSTMASTER_ADDRESS,
    address_for_member,
    is_mail_address,
    member_id_for_address,
)
from tlon_mail.store import MailStore


class NamedMember(Protocol):
    @property
    def name(self) -> str: ...


class MemberDirectory(Protocol):
    def get_all_ids(self) -> set[str]: ...
    def get_config(self, agent_id: str) -> NamedMember | None: ...


logger = get_logger(__name__)


class MemberAddress(TypedDict):

    id: str
    name: str
    address: str


class RecipientResolver:

    def __init__(
        self,
        agent_info_provider: MemberDirectory,
        tlon_paths: TlonPaths,
        external_owner: Callable[[str], str | None] | None = None,
    ) -> None:
        self._agent_info = agent_info_provider
        self._store = MailStore(tlon_paths.mail_database_file())
        self._external_owner = external_owner

    def list_members(self) -> list[MemberAddress]:
        human_ids = set(self._store.known_human_ids())
        candidates = set(self._agent_info.get_all_ids()) | human_ids
        if self._agent_info.get_config("adam") is not None:
            candidates.add("adam")
        members: dict[str, MemberAddress] = {}
        for candidate in candidates:
            address = address_for_member(candidate)
            local = member_id_for_address(address)
            if local is None or address == POSTMASTER_ADDRESS:
                continue
            member_id = self.resolve_member(address, human_ids=human_ids)
            if member_id is None or self._store.is_retired(member_id):
                continue
            config = self._agent_info.get_config(member_id)
            members[address] = {
                "id": local,
                "name": config.name if config is not None else local,
                "address": address,
            }
        return [members[address] for address in sorted(members)]

    def resolve_address(self, recipient: str, *, human_ids: set[str] | None = None) -> str | None:
        name = recipient.lstrip("@")
        if is_mail_address(name):
            return name
        if self._agent_info.get_config(name) is not None:
            return address_for_member(name)
        matches = [
            agent_id
            for agent_id in self._agent_info.get_all_ids()
            if (config := self._agent_info.get_config(agent_id)) and config.name == name
        ]
        if len(matches) == 1:
            return address_for_member(matches[0])
        if len(matches) > 1:
            logger.warning("recipient_ambiguous_display_name", recipient=name, matches=matches)
            return None
        username = name.removeprefix(HUMAN_ID_PREFIX)
        if self._known_human(username, human_ids):
            return address_for_member(f"{HUMAN_ID_PREFIX}{username}")
        return None

    def resolve_member(self, address: str, *, human_ids: set[str] | None = None) -> str | None:
        local = member_id_for_address(address)
        if local is None:
            return self._external_owner(address) if self._external_owner else None
        if self._agent_info.get_config(local) is not None:
            return local
        if self._known_human(local, human_ids):
            return f"{HUMAN_ID_PREFIX}{local}"
        return None

    def _known_human(self, username: str, human_ids: set[str] | None) -> bool:
        member_id = f"{HUMAN_ID_PREFIX}{username}"
        return (
            member_id in human_ids
            if human_ids is not None
            else self._store.member_exists(member_id)
        )
