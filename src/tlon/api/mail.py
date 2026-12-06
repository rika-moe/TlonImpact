import asyncio
from typing import Any

from tlon.agents.agent_registry import AgentRegistry
from tlon.organization.mail.post_office import PostRejected
from tlon.organization.mail.store import IdempotencyConflict, MailPage, MailStore
from tlon.organization.messaging.human_adapter import (
    DEFAULT_USERNAME,
    HUMAN_ID_PREFIX,
    AdapterManager,
)
from tlon_foundation.paths import TlonPaths

__all__ = ["DEFAULT_USERNAME", "MailFacade", "MailSubmissionError"]


class MailSubmissionError(ValueError):

    def __init__(self, message: str, reason: str, invalid_recipients: list[str]):
        super().__init__(message)
        self.reason = reason
        self.invalid_recipients = invalid_recipients


class MailFacade:

    def __init__(
        self,
        *,
        adapter_manager: AdapterManager,
        agent_registry: AgentRegistry,
        tlon_paths: TlonPaths,
    ):
        self._adapter_manager = adapter_manager
        self._registry = agent_registry
        self._paths = tlon_paths

    async def inbox(self, username: str, limit: int = 50) -> list[dict[str, Any]]:
        return (await self.inbox_page(username, limit))["mails"]

    async def inbox_page(
        self,
        username: str,
        limit: int = 50,
        before: str | None = None,
    ) -> MailPage:
        member_id = f"{HUMAN_ID_PREFIX}{username}"
        store = MailStore(self._paths.mail_database_file())
        await asyncio.to_thread(store.register_member, member_id)
        return await asyncio.to_thread(store.page, member_id, limit, before, include_read=True)

    async def member_inbox(self, member_id: str, limit: int = 50) -> list[dict[str, Any]] | None:
        page = await self.member_inbox_page(member_id, limit)
        return None if page is None else page["mails"]

    async def member_inbox_page(
        self,
        member_id: str,
        limit: int = 50,
        before: str | None = None,
    ) -> MailPage | None:
        store = MailStore(self._paths.mail_database_file())
        exists = await asyncio.to_thread(store.member_exists, member_id)
        if not exists and (
            member_id.startswith(HUMAN_ID_PREFIX) or self._registry.get_config(member_id) is None
        ):
            return None
        return await asyncio.to_thread(store.page, member_id, limit, before)

    async def set_read(
        self,
        username: str,
        read: bool,
        *,
        mail_id: str | None = None,
        thread_id: str | None = None,
    ) -> list[str]:
        store = MailStore(self._paths.mail_database_file())
        return await asyncio.to_thread(
            store.set_read,
            f"{HUMAN_ID_PREFIX}{username}",
            read,
            mail_id=mail_id,
            thread_id=thread_id,
        )

    async def send(
        self,
        username: str,
        content: str,
        *,
        to: list[str] | None = None,
        cc: list[str] | None = None,
        subject: str | None = None,
        in_reply_to: str | None = None,
        thread_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        try:
            post = await self._adapter_manager.publish_as(
                username,
                content,
                to=to,
                cc=cc,
                subject=subject,
                in_reply_to=in_reply_to,
                thread_id=thread_id,
                request_id=request_id,
            )
        except IdempotencyConflict as exc:
            raise MailSubmissionError(str(exc), "idempotency_conflict", []) from exc
        except PostRejected as exc:
            raise MailSubmissionError(str(exc), exc.reason, exc.invalid_recipients) from exc
        return post.to_dict()
