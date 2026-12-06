import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from tlon_foundation.logger import get_logger

logger = get_logger(__name__)


@dataclass
class ClientSession:

    id: str
    client_type: str
    connected_at: str
    mode: str = "chat"
    filters: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


class SessionManager:

    def __init__(self) -> None:
        self._sessions: dict[str, ClientSession] = {}
        self._counter = 0
        self._lock = asyncio.Lock()

        logger.info("session_manager_initialized")

    async def create_session(
        self,
        client_type: str,
        metadata: dict[str, Any] | None = None,
        filters: dict[str, Any] | None = None,
    ) -> ClientSession:
        async with self._lock:
            self._counter += 1
            session_id = f"{client_type}-{self._counter:04d}"

            session = ClientSession(
                id=session_id,
                client_type=client_type,
                connected_at=datetime.now(UTC).isoformat(),
                filters=dict(filters) if filters else {},
                metadata=metadata or {},
            )

            self._sessions[session_id] = session

        logger.info("session_created", session_id=session_id, client_type=client_type)
        return session

    async def close_session(self, session_id: str) -> bool:
        async with self._lock:
            session = self._sessions.pop(session_id, None)

        if session:
            logger.info("session_closed", session_id=session_id)
            return True

        return False

    def get_session(self, session_id: str) -> ClientSession | None:
        return self._sessions.get(session_id)

    def get_all_sessions(self) -> list[ClientSession]:
        return list(self._sessions.values())

    def get_session_count(self) -> int:
        return len(self._sessions)

    def update_session_mode(self, session_id: str, mode: str) -> bool:
        session = self._sessions.get(session_id)
        if session:
            session.mode = mode
            logger.debug("session_mode_updated", session_id=session_id, mode=mode)
            return True
        return False

    def update_session_filters(self, session_id: str, filters: dict[str, Any]) -> bool:
        session = self._sessions.get(session_id)
        if session:
            session.filters = filters
            logger.debug("session_filters_updated", session_id=session_id, filters=filters)
            return True
        return False
