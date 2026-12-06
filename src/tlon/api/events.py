from typing import Any

from tlon.organization.messaging.github_adapter import GitHubAdapter
from tlon.organization.messaging.human_adapter import AdapterManager
from tlon.organization.messaging.member_info import MemberInfo
from tlon_foundation.device import EventHandler
from tlon_foundation.events.event import EventType
from tlon_foundation.events.event_bus import EventBus

__all__ = ["EventsFacade", "MemberInfo"]


class EventsFacade:

    def __init__(
        self,
        *,
        event_bus: EventBus,
        adapter_manager: AdapterManager | None = None,
        github_adapter: GitHubAdapter | None = None,
    ):
        self._event_bus = event_bus
        self._adapter_manager = adapter_manager
        self._github_adapter = github_adapter
        self._subscriptions: dict[str, list[str]] = {}


    def subscribe_all(self, handler: EventHandler) -> str:
        token = f"events-sub-{len(self._subscriptions)}"
        self._subscriptions[token] = [
            self._event_bus.subscribe(event_type, handler) for event_type in EventType
        ]
        return token

    def unsubscribe(self, token: str) -> None:
        for subscription_id in self._subscriptions.pop(token, []):
            self._event_bus.unsubscribe(subscription_id)


    async def attach_human(self, username: str, session_id: str, sink: EventHandler) -> None:
        assert self._adapter_manager is not None, "human presence not wired"
        await self._adapter_manager.attach(username, session_id, sink)

    async def detach_human(self, session_id: str) -> None:
        if self._adapter_manager is not None:
            await self._adapter_manager.detach(session_id)

    def list_online_humans(self) -> list[MemberInfo]:
        if self._adapter_manager is None:
            return []
        return [
            MemberInfo(
                id=adapter.member_id,
                name=adapter.username,
                type="human",
                metadata={"session_count": adapter.session_count},
            )
            for adapter in self._adapter_manager.list_online()
        ]

    def get_online_human(self, username: str) -> MemberInfo | None:
        if self._adapter_manager is None:
            return None
        adapter = self._adapter_manager.get_adapter(username)
        if adapter is None:
            return None
        return MemberInfo(
            id=adapter.member_id,
            name=adapter.username,
            type="human",
            metadata={"session_count": adapter.session_count},
        )


    @property
    def github_enabled(self) -> bool:
        return self._github_adapter is not None

    async def receive_github_event(self, event_type: str, payload: dict[str, Any]) -> str | None:
        assert self._github_adapter is not None, "github ingress not configured"
        mail = await self._github_adapter.receive(event_type, payload)
        return mail.id if mail is not None else None
