import asyncio
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

from tlon.organization.mail.mail import Mail
from tlon.organization.mail.post_office import PostOffice
from tlon.organization.mail.store import StoredPost
from tlon.organization.messaging.member import Member
from tlon_foundation.component import Component
from tlon_foundation.device import Device
from tlon_foundation.events.event import Event, EventType
from tlon_foundation.events.event_bus import EventBus
from tlon_foundation.logger import get_logger
from tlon_foundation.paths import TlonPaths

if TYPE_CHECKING:
    pass

logger = get_logger(__name__)

DEFAULT_USERNAME = "guest"

HUMAN_ID_PREFIX = "human:"

EventHandler = Callable[[Event], None | Awaitable[None]]


class HumanAdapter(Member):

    def __init__(self, username: str, event_bus: EventBus, post_office: PostOffice):
        Component.__init__(self, name=f"HumanAdapter:{username}")
        Device.__init__(self, event_bus=event_bus, name=f"HumanAdapter:{username}")
        self._username = username
        self._post_office = post_office
        self._sinks: dict[str, EventHandler] = {}

    @property
    def username(self) -> str:
        return self._username

    @property
    def member_id(self) -> str:
        return f"{HUMAN_ID_PREFIX}{self._username}"

    @property
    def session_count(self) -> int:
        return len(self._sinks)

    def get_state(self) -> str:
        return "online" if self._sinks else "offline"

    def attach_session(self, session_id: str, sink: EventHandler) -> None:
        self._sinks[session_id] = sink

    def detach_session(self, session_id: str) -> None:
        self._sinks.pop(session_id, None)

    async def initialize(self) -> None:
        self.subscribe(EventType.MAIL_DELIVERED, self._on_mail_delivered)
        self._initialized = True
        logger.info("human_adapter_initialized", username=self._username)

    async def shutdown(self) -> None:
        self.unsubscribe_all()
        self._initialized = False
        logger.info("human_adapter_shutdown", username=self._username)

    async def _on_mail_delivered(self, event: Event) -> None:
        payload = event.payload
        if not isinstance(payload, dict):
            return
        if payload.get("recipient") != self.member_id:
            return

        mail = payload.get("mail")
        for sink in list(self._sinks.values()):
            await self._safe_call(sink, event)

        logger.debug(
            "human_mail_pushed",
            username=self._username,
            mail_id=mail.id if isinstance(mail, Mail) else None,
            session_count=len(self._sinks),
        )

    async def _safe_call(self, sink: EventHandler, event: Event) -> None:
        try:
            if asyncio.iscoroutinefunction(sink):
                await sink(event)
            else:
                sink(event)
        except Exception as e:
            logger.error("human_mail_sink_error", username=self._username, error=str(e))

    async def speak(
        self,
        content: str,
        to: list[str] | None = None,
        cc: list[str] | None = None,
        subject: str | None = None,
        in_reply_to: str | None = None,
        thread_id: str | None = None,
        request_id: str | None = None,
    ) -> StoredPost:
        return await self._post_office.send(
            from_address=self.address,
            content=content,
            to=to or [],
            cc=cc,
            subject=subject,
            in_reply_to=in_reply_to,
            thread_id=thread_id,
            request_id=request_id,
        )


class AdapterManager(Component):

    def __init__(
        self,
        event_bus: EventBus,
        post_office: PostOffice,
        tlon_paths: TlonPaths,
    ):
        super().__init__(name="AdapterManager")
        self._event_bus = event_bus
        self._paths = tlon_paths
        self._adapters: dict[str, HumanAdapter] = {}
        self._post_office = post_office
        self._sessions: dict[str, str] = {}
        self._lock = asyncio.Lock()

    async def initialize(self) -> None:
        self._initialized = True
        logger.info("adapter_manager_initialized")

    async def shutdown(self) -> None:
        for adapter in list(self._adapters.values()):
            await adapter.shutdown()
        self._adapters.clear()
        self._sessions.clear()
        self._initialized = False
        logger.info("adapter_manager_shutdown")

    async def attach(self, username: str, session_id: str, sink: EventHandler) -> HumanAdapter:
        async with self._lock:
            adapter = await self._get_or_create_adapter(username)
            adapter.attach_session(session_id, sink)
            self._sessions[session_id] = username
            logger.info(
                "human_session_attached",
                username=username,
                session_id=session_id,
                session_count=adapter.session_count,
            )
            return adapter

    async def _get_or_create_adapter(self, username: str) -> HumanAdapter:
        adapter = self._adapters.get(username)
        if adapter is None:
            adapter = HumanAdapter(username, self._event_bus, self._post_office)
            await asyncio.to_thread(self._post_office.store.register_member, adapter.member_id)
            await adapter.initialize()
            self._adapters[username] = adapter
            logger.info(
                "human_adapter_created",
                username=username,
                member_id=adapter.member_id,
            )
        return adapter

    async def detach(self, session_id: str) -> None:
        async with self._lock:
            username = self._sessions.pop(session_id, None)
            if username is None:
                return

            adapter = self._adapters.get(username)
            if adapter is None:
                return

            adapter.detach_session(session_id)
            logger.info(
                "human_session_detached",
                username=username,
                session_id=session_id,
                session_count=adapter.session_count,
            )

            if adapter.session_count == 0:
                await adapter.shutdown()
                del self._adapters[username]
                logger.info("human_adapter_removed", username=username)

    async def publish_as(
        self,
        username: str,
        content: str,
        to: list[str] | None = None,
        cc: list[str] | None = None,
        subject: str | None = None,
        in_reply_to: str | None = None,
        thread_id: str | None = None,
        request_id: str | None = None,
    ) -> StoredPost:
        async with self._lock:
            existing = self._adapters.get(username)
            transient = existing is None
            adapter = (
                existing if existing is not None else await self._get_or_create_adapter(username)
            )

        try:
            return await adapter.speak(
                content,
                to=to,
                cc=cc,
                subject=subject,
                in_reply_to=in_reply_to,
                thread_id=thread_id,
                request_id=request_id,
            )
        finally:
            if transient:
                async with self._lock:
                    if adapter.session_count == 0:
                        await adapter.shutdown()
                        if self._adapters.get(username) is adapter:
                            del self._adapters[username]
                        logger.info("human_adapter_removed", username=username)

    def get_adapter(self, username: str) -> HumanAdapter | None:
        return self._adapters.get(username)

    def list_online(self) -> list[HumanAdapter]:
        return [self._adapters[name] for name in sorted(self._adapters)]

    def username_for(self, session_id: str) -> str | None:
        return self._sessions.get(session_id)
