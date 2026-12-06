from collections.abc import Callable, Mapping

from tlon_foundation.paths import TlonPaths
from tlon_gitea.execution_access import GiteaExecutionAccess
from tlon_gitea.members_coordinator import GiteaMembersCoordinator
from tlon_gitea.projects_coordinator import GiteaProjectError, GiteaProjectsCoordinator
from tlon_gitea.service import GiteaService
from tlon_gitea.storage import GiteaError
from tlon_gitea.webhooks_coordinator import GiteaWebhookCoordinator, GiteaWebhookError
from tlon_mail.post_office import PostOffice

__all__ = ["GiteaFacade", "GiteaProjectError", "GiteaWebhookCoordinator", "GiteaWebhookError"]


class GiteaFacade:
    def __init__(
        self,
        paths: TlonPaths,
        *,
        port: int = 3000,
        members: Callable[[], Mapping[str, str]] | None = None,
        post_office: PostOffice | None = None,
    ) -> None:
        self._service = GiteaService(paths, port=port)
        self.projects = GiteaProjectsCoordinator(paths, self._service, members)
        self._members = GiteaMembersCoordinator(paths, self._service, members) if members else None
        self.webhooks = (
            GiteaWebhookCoordinator(paths, self._service, members, post_office)
            if members is not None and post_office is not None
            else None
        )

    def status(self) -> dict[str, object]:
        status = self._service.status()
        if self._members is not None:
            status["members"] = self._members.status()
        if self.webhooks is not None:
            status["webhooks"] = self.webhooks.status()
        return status

    async def ensure_started(self) -> dict[str, object]:
        await self._service.ensure_started()
        if self.webhooks is not None:
            await self.webhooks.recover()
        if self._members is not None:
            self._members.start()
        return self.status()

    async def shutdown(self) -> None:
        if self.webhooks is not None:
            await self.webhooks.shutdown()
        await self.projects.shutdown()
        if self._members is not None:
            await self._members.shutdown()
        await self._service.shutdown()

    async def execution_access(self, member_id: str) -> GiteaExecutionAccess:
        if self._members is None:
            raise GiteaError("Member synchronization is not configured")
        return await self._members.execution_access(member_id)
