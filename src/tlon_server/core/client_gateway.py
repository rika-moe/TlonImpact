import asyncio
from pathlib import Path
from typing import Any

from tlon_foundation.component import Component
from tlon_foundation.logger import get_logger
from tlon_server.application.members import MemberInfo

from .member_directory import MemberDirectory
from .notification_service import EventHandler, NotificationService
from .session_manager import ClientSession, SessionManager

logger = get_logger(__name__)


class ClientGateway(Component):

    def __init__(
        self,
        *,
        session_manager: SessionManager,
        notification_service: NotificationService,
        member_directory: MemberDirectory,
        data_dir: Path,
        host: str,
        port: int,
    ):
        super().__init__(name="ClientGateway")

        self._session_manager = session_manager
        self._notifications = notification_service
        self._member_directory = member_directory

        self.host = host
        self.port = port
        self.data_dir = data_dir

        self._running = False
        self._shutdown_event = asyncio.Event()

        logger.info("client_gateway_constructed", host=host, port=port)

    async def initialize(self) -> None:
        logger.info("client_gateway_initializing")

        await self._notifications.initialize()

        self._running = True
        self._initialized = True
        logger.info("client_gateway_initialized")

    async def shutdown(self) -> None:
        if not self._running:
            return

        logger.info("client_gateway_shutdown_started")

        self._running = False
        self._shutdown_event.set()
        self._initialized = False

        await self._notifications.shutdown()

        logger.info("client_gateway_shutdown_completed")


    async def open_session(
        self,
        client_type: str,
        metadata: dict[str, Any] | None = None,
        filters: dict[str, Any] | None = None,
    ) -> ClientSession:
        session = await self._session_manager.create_session(
            client_type=client_type, metadata=metadata, filters=filters
        )
        logger.info("client_connected", session_id=session.id, client_type=client_type)
        return session

    def set_event_handler(self, session_id: str, handler: EventHandler) -> None:
        self._notifications.register_handler(session_id, handler)

    async def disconnect_client(self, session_id: str) -> bool:
        self._notifications.unregister_handler(session_id)

        result = await self._session_manager.close_session(session_id)

        if result:
            logger.info("client_disconnected", session_id=session_id)

        return result

    def get_session(self, session_id: str) -> ClientSession | None:
        return self._session_manager.get_session(session_id)

    def get_all_sessions(self) -> list[ClientSession]:
        return self._session_manager.get_all_sessions()

    async def update_session_mode(self, session_id: str, mode: str) -> bool:
        return self._session_manager.update_session_mode(session_id, mode)

    async def update_session_filters(self, session_id: str, filters: dict[str, Any]) -> bool:
        return self._session_manager.update_session_filters(session_id, filters)


    def get_all_members(self) -> list[MemberInfo]:
        return self._member_directory.list_all()

    def get_member_names(self) -> list[str]:
        return self._member_directory.get_member_names()

    def get_member(self, member_id: str) -> MemberInfo | None:
        return self._member_directory.get_member(member_id)


    def is_running(self) -> bool:
        return self._running
