import asyncio
import threading
from contextlib import suppress

import docker

from tlon_gitea.execution_access import GiteaAccessProvider
from tlon_gitea.execution_image import ensure_gitea_image, execution_environment
from tlon_sandbox.docker_runtime import ExecutionSettings


class GiteaExecutionProfile:
    def __init__(self, access: GiteaAccessProvider | None) -> None:
        self._access = access
        self._image: str | None = None

    async def prepare(self, client: docker.DockerClient) -> None:
        if self._image is not None:
            return
        stop = threading.Event()
        building = asyncio.create_task(asyncio.to_thread(ensure_gitea_image, client, stop=stop))
        try:
            self._image = await asyncio.shield(building)
        except asyncio.CancelledError:
            stop.set()
            while not building.done():
                with suppress(Exception, asyncio.CancelledError):
                    await asyncio.shield(building)
            with suppress(Exception):
                building.result()
            raise

    async def resolve(self, member_id: str) -> ExecutionSettings:
        if self._access is None:
            raise RuntimeError("Gitea member access is unavailable")
        if self._image is None:
            raise RuntimeError("Gitea development image has not been prepared")
        access = await self._access(member_id)
        return ExecutionSettings(
            self._image,
            access.network,
            execution_environment(access.url, access.username, access.token),
        )
