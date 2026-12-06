import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from tlon_members.lifecycle_service.ports import (
    AgentLifecycle,
    MemberDirectory,
    SelfStateReader,
    StopRejectedError,
)

RequestPublisher = Callable[[str, str, str], Awaitable[None]]


class LifecycleUnavailableError(RuntimeError):
    pass


class LifecycleService:
    def __init__(
        self,
        member_id: str,
        *,
        registry: AgentLifecycle | None = None,
        directory: MemberDirectory | None = None,
        state_reader: SelfStateReader | None = None,
        publish_request: RequestPublisher | None = None,
        start_all_candidates: Callable[[], list[str]] | None = None,
    ) -> None:
        self.member_id = member_id
        self.registry = registry
        self.directory = directory
        self.state_reader = state_reader
        self.publish_request = publish_request
        self.start_all_candidates = start_all_candidates

    async def spawn(self, args: dict[str, Any], run_id: str) -> dict[str, Any]:
        if self.registry is None:
            raise LifecycleUnavailableError("member lifecycle registry is not bound")
        config = await self.registry.spawn_member(
            prototype=args["prototype"],
            name=args["name"],
            spawner_id=self.member_id,
            run_id=run_id,
            params=args.get("params"),
        )
        return {
            "agent_id": config.id,
            "name": config.name,
            "prototype": config.prototype,
            "spawn_depth": config.spawn_depth,
        }

    async def members(self) -> list[dict[str, str]]:
        if self.directory is None:
            raise LifecycleUnavailableError("member directory is not bound")
        members = await asyncio.to_thread(self.directory.list_members)
        return [
            {"id": member["id"], "name": member["name"], "address": member["address"]}
            for member in members
        ]

    async def self_state(self) -> dict[str, Any]:
        if self.state_reader is None:
            raise LifecycleUnavailableError("member scheduling state reader is not bound")
        status = await self.state_reader.get_agent_status(self.member_id)
        if status is None:
            raise StopRejectedError("unknown_agent", "member does not exist")
        return status

    async def request(self, action: str, agent_id: str, reason: str) -> dict[str, Any]:
        if self.member_id != "adam" and agent_id != self.member_id:
            raise StopRejectedError(
                "forbidden", "members may only manage their own scheduling state"
            )
        if self.publish_request is None:
            raise LifecycleUnavailableError("member lifecycle request publisher is not bound")
        await self.publish_request(action, agent_id, reason)
        return {"action": action, "agent_id": agent_id, "reason": reason}

    async def request_all(self, reason: str) -> list[dict[str, Any]]:
        if self.member_id != "adam":
            raise StopRejectedError("forbidden", "only adam may start all members")
        if self.start_all_candidates is None:
            raise LifecycleUnavailableError("member boot candidates are not bound")
        return [
            await self.request("start", member_id, reason)
            for member_id in self.start_all_candidates()
        ]
