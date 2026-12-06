import asyncio
from typing import TYPE_CHECKING

from tlon_foundation.events.event import Event, EventType
from tlon_foundation.logger import get_logger

if TYPE_CHECKING:
    from tlon_members.agent_registry import AgentRegistry

logger = get_logger(__name__)


class IdleReaper:

    IDLE_CHECK_INTERVAL_SECONDS = 30

    def __init__(self, registry: "AgentRegistry") -> None:
        self._registry = registry

    async def run(self) -> None:
        registry = self._registry
        while True:
            await asyncio.sleep(self.IDLE_CHECK_INTERVAL_SECONDS)
            for agent_id in list(registry._agents.keys()):
                try:
                    await self._report_if_idle(agent_id)
                except Exception as e:
                    logger.error("agent_idle_check_failed", agent_id=agent_id, error=str(e))

    async def _report_if_idle(self, agent_id: str) -> None:
        registry = self._registry
        config = registry._agent_info.get_config(agent_id)
        if not config or not registry.is_lazy(agent_id):
            return

        agent = registry._agents.get(agent_id)
        if agent is None:
            return
        if agent.is_busy or agent.idle_seconds < config.idle_timeout_seconds:
            return

        idle = int(agent.idle_seconds)
        logger.info("agent_idle_detected", agent_id=agent_id, idle_seconds=idle)
        await registry.event_bus.publish(
            Event(
                type=EventType.AGENT_IDLE,
                payload={"agent_id": agent_id, "idle_seconds": idle},
                source="agent_registry",
            )
        )

    async def drain(self, agent_id: str, reason: str) -> None:
        registry = self._registry
        config = registry._agent_info.get_config(agent_id)
        if not config or not registry.is_lazy(agent_id):
            return

        agent = registry._agents.get(agent_id)
        if agent is None:
            return
        if agent.is_busy or agent.idle_seconds < config.idle_timeout_seconds:
            return

        lock = registry._wake_locks.setdefault(agent_id, asyncio.Lock())
        async with lock:
            agent = registry._agents.get(agent_id)
            if agent is None:
                return
            if agent.is_busy:
                return
            if agent.idle_seconds < config.idle_timeout_seconds:
                return

            registry._agents.pop(agent_id)
            registry.defer_mail_rescue(agent_id)
            idle = int(agent.idle_seconds)
            try:
                await agent.shutdown()
            except asyncio.CancelledError:
                registry._agents[agent_id] = agent
                raise
            except Exception as e:
                logger.error("agent_sleep_failed", agent_id=agent_id, error=str(e))
                return

            logger.info("agent_waiting", agent_id=agent_id, idle_seconds=idle, reason=reason)
            await registry.event_bus.publish(
                Event(
                    type=EventType.AGENT_WAITING,
                    payload={"agent_id": agent_id, "state": "waiting"},
                    source="agent_registry",
                )
            )
