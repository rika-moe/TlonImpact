from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import TYPE_CHECKING, Any

from tlon_foundation.events.event import Event, EventType
from tlon_foundation.logger import get_logger

if TYPE_CHECKING:
    from tlon_foundation.events.event_bus import EventBus

logger = get_logger(__name__)

EventHandler = Callable[[Event], None] | Callable[[Event], Coroutine[Any, Any, None]]


class Device:

    def __init__(
        self,
        *,
        event_bus: EventBus,
        name: str | None = None,
    ):
        self._name = name or self.__class__.__name__
        self._event_bus = event_bus
        self._subscriptions: dict[str, str] = {}

    @property
    def name(self) -> str:
        return self._name

    @property
    def event_bus(self) -> EventBus:
        return self._event_bus


    def subscribe(
        self,
        event_type: EventType,
        handler: EventHandler,
    ) -> str:
        sub_id = self._event_bus.subscribe(event_type, handler)
        internal_id = f"{event_type.value}:{len(self._subscriptions)}"
        self._subscriptions[internal_id] = sub_id
        logger.debug("event_subscribed", name=self.name, event_type=event_type.value)
        return internal_id

    def unsubscribe(self, internal_id: str) -> bool:
        if internal_id not in self._subscriptions:
            return False

        sub_id = self._subscriptions.pop(internal_id)
        self._event_bus.unsubscribe(sub_id)
        logger.debug("event_unsubscribed", name=self.name, internal_id=internal_id)
        return True

    def unsubscribe_all(self) -> None:
        for internal_id in list(self._subscriptions.keys()):
            self.unsubscribe(internal_id)


    async def publish(self, event: Event) -> None:
        await self._event_bus.publish(event)

    async def emit(
        self,
        event_type: EventType,
        payload: Any,
        *,
        source: str | None = None,
        trace_id: str | None = None,
        span_id: str | None = None,
        parent_span_id: str | None = None,
    ) -> None:
        event = Event(
            type=event_type,
            payload=payload,
            source=source or self.name,
            trace_id=trace_id,
            span_id=span_id,
            parent_span_id=parent_span_id,
        )
        await self._event_bus.publish(event)
