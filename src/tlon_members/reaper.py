import asyncio
from collections.abc import Callable

from tlon_foundation.events.event import Event, EventType
from tlon_foundation.events.event_bus import EventBus
from tlon_foundation.logger import get_logger

logger = get_logger(__name__)


class IdleReaper:
    IDLE_CHECK_INTERVAL_SECONDS = 30

    def __init__(
        self, idle_members: Callable[[], list[tuple[str, int]]], event_bus: EventBus
    ) -> None:
        self._idle_members = idle_members
        self._event_bus = event_bus

    async def run(self) -> None:
        while True:
            await asyncio.sleep(self.IDLE_CHECK_INTERVAL_SECONDS)
            await self.report_idle()

    async def report_idle(self) -> None:
        for agent_id, idle in self._idle_members():
            try:
                logger.info("agent_idle_detected", agent_id=agent_id, idle_seconds=idle)
                await self._event_bus.publish(
                    Event(
                        type=EventType.AGENT_IDLE,
                        payload={"agent_id": agent_id, "idle_seconds": idle},
                        source="agent_registry",
                    )
                )
            except Exception as e:
                logger.error("agent_idle_check_failed", agent_id=agent_id, error=str(e))
