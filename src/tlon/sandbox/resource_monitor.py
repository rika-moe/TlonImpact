import asyncio
import contextlib
from dataclasses import dataclass
from typing import Any, cast

import docker
from docker.utils import parse_bytes

from tlon.sandbox.docker_client import create_docker_client
from tlon.sandbox.docker_runtime import EXEC_NAME_MARKER
from tlon_foundation.component import Component
from tlon_foundation.execution import bind_execution
from tlon_foundation.logger import get_logger

logger = get_logger(__name__)

CONTAINER_NAME_PREFIX = "tlon-agent-"


@dataclass(frozen=True)
class ContainerUsage:

    agent_id: str
    memory_bytes: int
    memory_limit_bytes: int
    cpu_percent: float


def _cpu_percent(stats: dict[str, Any]) -> float:
    cpu_stats: dict[str, Any] = stats.get("cpu_stats") or {}
    precpu_stats: dict[str, Any] = stats.get("precpu_stats") or {}
    cpu_usage: dict[str, Any] = cpu_stats.get("cpu_usage") or {}
    precpu_usage: dict[str, Any] = precpu_stats.get("cpu_usage") or {}
    cpu_delta = (cpu_usage.get("total_usage") or 0) - (precpu_usage.get("total_usage") or 0)
    system_delta = (cpu_stats.get("system_cpu_usage") or 0) - (
        precpu_stats.get("system_cpu_usage") or 0
    )
    if system_delta <= 0:
        return 0.0
    online_cpus = cpu_stats.get("online_cpus")
    if online_cpus is None:
        online_cpus = len(cpu_usage.get("percpu_usage") or []) or 1
    return (cpu_delta / system_delta) * online_cpus * 100.0


def _container_usage(container_name: str, stats: dict[str, Any]) -> ContainerUsage:
    memory_stats: dict[str, Any] = stats.get("memory_stats") or {}
    agent_id = container_name.removeprefix(CONTAINER_NAME_PREFIX).partition(EXEC_NAME_MARKER)[0]
    return ContainerUsage(
        agent_id=agent_id,
        memory_bytes=memory_stats.get("usage") or 0,
        memory_limit_bytes=memory_stats.get("limit") or 0,
        cpu_percent=_cpu_percent(stats),
    )


class ContainerResourceMonitor(Component):

    def __init__(self, interval: float = 30.0, memory_budget: str = ""):
        super().__init__(name="ContainerResourceMonitor")
        self._interval = interval
        self._budget_bytes: int | None = None
        if memory_budget:
            try:
                self._budget_bytes = int(parse_bytes(memory_budget))
            except Exception as e:
                logger.warning(
                    "container_memory_budget_invalid", budget=memory_budget, error=str(e)
                )
        self._client: docker.DockerClient | None = None
        self._task: asyncio.Task[None] | None = None
        self._latest: dict[str, ContainerUsage] = {}

    async def initialize(self) -> None:
        try:
            self._client = await asyncio.to_thread(create_docker_client)
        except Exception as e:
            logger.warning("container_monitor_docker_unreachable", error=str(e))
            self._client = None
        with bind_execution(None):
            self._task = asyncio.create_task(self._run())
        self._initialized = True
        logger.info("container_resource_monitor_initialized", interval=self._interval)

    async def shutdown(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        if self._client is not None:
            await asyncio.to_thread(self._client.close)
            self._client = None
        self._initialized = False
        logger.info("container_resource_monitor_shutdown")

    def stats_snapshot(self) -> dict[str, dict[str, float]]:
        return {
            agent_id: {
                "memory_bytes": float(usage.memory_bytes),
                "memory_limit_bytes": float(usage.memory_limit_bytes),
                "cpu_percent": usage.cpu_percent,
            }
            for agent_id, usage in self._latest.items()
        }

    async def _run(self) -> None:
        while True:
            self._latest = await self._collect()
            await asyncio.sleep(self._interval)

    async def _collect(self) -> dict[str, ContainerUsage]:
        if self._client is None:
            return {}
        try:
            containers = await asyncio.to_thread(
                self._client.containers.list, filters={"name": CONTAINER_NAME_PREFIX}
            )
            usage: dict[str, ContainerUsage] = {}
            for container in containers:
                name = container.name
                if not name:
                    continue
                stats = cast(
                    dict[str, Any],
                    await asyncio.to_thread(container.stats, stream=False),
                )
                entry = _container_usage(name, stats)
                prev = usage.get(entry.agent_id)
                usage[entry.agent_id] = (
                    entry
                    if prev is None
                    else ContainerUsage(
                        agent_id=entry.agent_id,
                        memory_bytes=prev.memory_bytes + entry.memory_bytes,
                        memory_limit_bytes=entry.memory_limit_bytes,
                        cpu_percent=prev.cpu_percent + entry.cpu_percent,
                    )
                )
            self._check_budget(usage)
            return usage
        except Exception as e:
            logger.warning("container_resource_collect_failed", error=str(e))
            return {}

    def _check_budget(self, usage: dict[str, ContainerUsage]) -> None:
        if self._budget_bytes is None:
            return
        total = sum(u.memory_bytes for u in usage.values())
        if total > self._budget_bytes:
            logger.warning(
                "container_memory_budget_exceeded",
                total_bytes=total,
                budget_bytes=self._budget_bytes,
                container_count=len(usage),
            )
