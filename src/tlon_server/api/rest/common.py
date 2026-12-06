import asyncio
import json
from typing import Any

from aiohttp import web

from tlon_server.application.arena import ArenaFacade
from tlon_server.application.config import ConfigFacade
from tlon_server.application.events import EventsFacade
from tlon_server.application.gitea import GiteaFacade
from tlon_server.application.mail import MailFacade
from tlon_server.application.members import MembersFacade
from tlon_server.application.model_setup import ModelSetupFacade
from tlon_server.application.observability import ObservabilityFacade
from tlon_server.application.prototypes import PrototypesFacade
from tlon_server.core.client_gateway import ClientGateway
from tlon_server.core.local_identity import LocalIdentity


class RestHandlerBase:

    client_gateway: ClientGateway
    members: MembersFacade | None
    mail: MailFacade | None
    prototypes: PrototypesFacade | None
    observability: ObservabilityFacade | None
    configs: ConfigFacade | None
    events: EventsFacade | None
    gitea: GiteaFacade | None
    arena: ArenaFacade | None
    model_setup: ModelSetupFacade | None
    debug: bool
    identity: LocalIdentity
    github_ingress: bool
    github_webhook_secret: str | None
    _sse_queues: dict[str, asyncio.Queue[str | None]]

    def _json_response(self, data: Any, status: int = 200) -> web.Response:
        return web.Response(
            text=json.dumps(data, ensure_ascii=False, default=str),
            status=status,
            content_type="application/json",
        )


def _parse_limit(request: web.Request, default: int = 100, maximum: int = 1000) -> int:
    try:
        return min(int(request.query.get("limit", default)), maximum)
    except ValueError:
        return default
