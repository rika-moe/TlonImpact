import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from tlon_foundation.component import Component
from tlon_foundation.events.event import Event, EventType
from tlon_foundation.logger import get_logger
from tlon_server.application.events import EventsFacade

from .session_manager import ClientSession, SessionManager

logger = get_logger(__name__)


EventHandler = Callable[[Event], None | Awaitable[None]]

MODE_EVENT_PATTERNS: dict[str, tuple[str, ...]] = {
    "chat": (
        "mail.*",
        "agent.response",
        "agent.started",
        "agent.stopped",
        "agent.retired",
        "agent.state_changed",
        "agent.sleeping",
        "agent.error",
        "system.*",
    ),
    "agent": ("agent.*",),
}


class NotificationService(Component):

    def __init__(
        self,
        *,
        events: EventsFacade,
        session_manager: SessionManager,
    ):
        Component.__init__(self, name="NotificationService")

        self._events = events
        self._session_manager = session_manager

        self._handlers: dict[str, EventHandler] = {}

        self._subscription: str | None = None

        self._lock = asyncio.Lock()

        logger.info("notification_service_constructed")

    async def initialize(self) -> None:
        self._subscription = self._events.subscribe_all(self._on_event)
        logger.info("notification_service_initialized")
        self._initialized = True

    async def shutdown(self) -> None:
        async with self._lock:
            self._handlers.clear()

        if self._subscription is not None:
            self._events.unsubscribe(self._subscription)
            self._subscription = None
        self._initialized = False
        logger.info("notification_service_shutdown")

    def register_handler(self, session_id: str, handler: EventHandler) -> None:
        self._handlers[session_id] = handler
        logger.debug("event_handler_registered", session_id=session_id)

    def unregister_handler(self, session_id: str) -> None:
        self._handlers.pop(session_id, None)
        logger.debug("event_handler_unregistered", session_id=session_id)

    async def push_to_session(self, session_id: str, event: Event) -> bool:
        handler = self._handlers.get(session_id)
        if not handler:
            return False

        await self._safe_call(handler, event)
        return True

    async def broadcast(self, event: Event, exclude_session: str | None = None) -> None:
        handlers = list(self._handlers.items())

        for session_id, handler in handlers:
            if session_id == exclude_session:
                continue
            await self._safe_call(handler, event)

    async def _on_event(self, event: Event) -> None:
        sessions = self._session_manager.get_all_sessions()

        for session in sessions:
            if not self._should_send_to_session(session, event):
                continue

            handler = self._handlers.get(session.id)
            if handler:
                await self._safe_call(handler, event)

    def _should_send_to_session(self, session: ClientSession, event: Event) -> bool:
        if event.type == EventType.MAIL_DELIVERED and session.mode == "chat":
            return False

        event_type = event.type.value if isinstance(event.type, EventType) else str(event.type)

        mode_patterns = MODE_EVENT_PATTERNS.get(session.mode)
        if mode_patterns is not None and not self._match_any_event_type(event_type, mode_patterns):
            return False

        filters = session.filters
        if not filters:
            return True

        trace_filter = filters.get("trace_id")
        if trace_filter and self._event_trace_id(event) != trace_filter:
            return False

        event_types = filters.get("event_types")
        if event_types and not self._match_any_event_type(event_type, event_types):
            return False

        excluded_types = filters.get("exclude_event_types")
        if excluded_types and self._match_any_event_type(event_type, excluded_types):
            return False

        if "agent" in filters:
            agent_filter = filters["agent"]
            if not self._match_filter(event.source, agent_filter):
                return False

        return True

    @staticmethod
    def _event_trace_id(event: Event) -> str | None:
        if event.trace_id:
            return event.trace_id
        if isinstance(event.payload, dict):
            return event.payload.get("trace_id")
        return None

    @staticmethod
    def _match_any_event_type(event_type: str, patterns: Any) -> bool:
        for pattern in patterns:
            if pattern == "*":
                return True
            if pattern.endswith(".*"):
                if event_type.startswith(pattern[:-1]):
                    return True
            elif event_type == pattern:
                return True
        return False

    def _match_filter(self, value: str, pattern: str) -> bool:
        if pattern == "*":
            return True
        if "*" in pattern:
            prefix = pattern.replace("*", "")
            return value.startswith(prefix)
        return value == pattern

    async def _safe_call(self, handler: EventHandler, event: Event) -> None:
        try:
            if asyncio.iscoroutinefunction(handler):
                await handler(event)
            else:
                handler(event)
        except Exception as e:
            logger.error("event_handler_error", error=str(e), exc_info=True)

    def get_handler_count(self) -> int:
        return len(self._handlers)
