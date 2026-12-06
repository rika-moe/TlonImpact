from aiohttp import web

from tlon_server.application.gitea import GiteaProjectError

from .common import RestHandlerBase


class AdminGiteaHandlers(RestHandlerBase):
    async def handle_gitea_projects(self, request: web.Request) -> web.Response:
        assert self.gitea is not None
        try:
            return self._json_response(await self.gitea.projects.list_projects())
        except GiteaProjectError as exc:
            return self._json_response({"error": str(exc)}, status=exc.status)

    async def handle_configure_gitea_project(self, request: web.Request) -> web.Response:
        assert self.gitea is not None
        try:
            body = await request.json()
        except (ValueError, TypeError):
            return self._json_response({"error": "项目参数无效。"}, status=400)
        try:
            return self._json_response(await self.gitea.projects.configure(body))
        except GiteaProjectError as exc:
            return self._json_response({"error": str(exc)}, status=exc.status)

    async def handle_gitea_reviewer(self, request: web.Request) -> web.Response:
        assert self.gitea is not None
        try:
            body = await request.json()
        except (ValueError, TypeError):
            return self._json_response({"error": "reviewer 参数无效。"}, status=400)
        try:
            return self._json_response(
                await self.gitea.projects.set_reviewer(
                    request.match_info["name"], request.match_info["member_id"], body
                )
            )
        except GiteaProjectError as exc:
            return self._json_response({"error": str(exc)}, status=exc.status)
