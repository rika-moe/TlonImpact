import asyncio
import time
from collections import deque
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from tlon.observability.ports import OrphanMailProvider
from tlon.organization.mail.guardian_provider import GuardianAgentInfoProvider
from tlon.organization.mail.mail import address_for_member
from tlon.organization.mail.mailbox import Mailbox
from tlon.organization.mail.resolver import RecipientResolver
from tlon_foundation.events.event import Event, EventType
from tlon_foundation.execution import bind_execution
from tlon_foundation.logger import get_logger
from tlon_foundation.paths import TlonPaths

if TYPE_CHECKING:
    from tlon.base.config import AgentInfoProvider
    from tlon_foundation.events.event_bus import EventBus

logger = get_logger(__name__)

ORPHAN_REPORT_CAP = 20


def _payload_value(payload: Any, key: str) -> Any:
    if isinstance(payload, dict):
        return payload.get(key)
    return getattr(payload, key, None)


def _mail_timestamp(value: str) -> datetime | None:
    try:
        ts = datetime.fromisoformat(value)
    except ValueError:
        return None
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)
    return ts


async def collect_orphan_mails(
    members: dict[str, str],
    *,
    tlon_paths: TlonPaths,
    orphan_mail_days: int,
    report_cap: int = ORPHAN_REPORT_CAP,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    min_age = timedelta(days=orphan_mail_days)

    orphans: list[dict[str, Any]] = []
    scanned_members: list[str] = []
    failed_members: list[str] = []
    for public_id, member_id in sorted(members.items()):
        try:
            found = await _orphans_for(
                member_id, Mailbox(tlon_paths.mail_database_file(), member_id), now, min_age
            )
        except Exception as e:
            logger.error("orphan_scan_member_failed", member_id=member_id, error=str(e))
            failed_members.append(public_id)
            continue
        scanned_members.append(public_id)
        orphans.extend(found)

    orphans.sort(key=lambda entry: entry["age_days"], reverse=True)
    return {
        "scanned_members": scanned_members,
        "scanned_count": len(scanned_members),
        "failed_members": failed_members,
        "orphan_count": len(orphans),
        "orphans": orphans[:report_cap],
    }


async def _orphans_for(
    member_id: str,
    mailbox: Mailbox,
    now: datetime,
    min_age: timedelta,
) -> list[dict[str, Any]]:
    own_address = address_for_member(member_id)
    orphans: list[dict[str, Any]] = []
    for mail in await mailbox.sent():
        if mail.in_reply_to is not None:
            continue
        timestamp = _mail_timestamp(mail.timestamp)
        if timestamp is None:
            continue
        age = now - timestamp
        if age < min_age:
            continue
        thread = await mailbox.thread_incoming(mail.thread_id)
        answered = any(
            reply.in_reply_to is not None and reply.from_address != own_address for reply in thread
        )
        if answered:
            continue
        orphans.append(
            {
                "mail_id": mail.id,
                "from": mail.from_address,
                "to": list(mail.to),
                "subject": mail.subject,
                "age_days": round(age.total_seconds() / 86400, 1),
            }
        )
    return orphans


def orphan_mail_provider(
    tlon_paths: TlonPaths,
    agent_info: "AgentInfoProvider",
    orphan_mail_days: int = 3,
) -> OrphanMailProvider:

    resolver = RecipientResolver(GuardianAgentInfoProvider(agent_info), tlon_paths)

    def members() -> dict[str, str]:
        return {
            member["id"]: owner
            for member in resolver.list_members()
            if (owner := resolver.resolve_member(member["address"])) is not None
        }

    async def scan() -> dict[str, Any]:
        return await collect_orphan_mails(
            await asyncio.to_thread(members),
            tlon_paths=tlon_paths,
            orphan_mail_days=orphan_mail_days,
        )

    return scan


class PublicHealthMonitor:

    ORPHAN_REPORT_CAP = ORPHAN_REPORT_CAP

    def __init__(
        self,
        event_bus: "EventBus",
        agent_info_provider: "AgentInfoProvider",
        tlon_paths: TlonPaths,
        *,
        health_scan_interval_seconds: float = 3600.0,
        orphan_mail_days: int = 3,
        noisy_window_seconds: float = 60.0,
        noisy_threshold: int = 20,
        noisy_cooldown_seconds: float = 600.0,
    ) -> None:
        self._event_bus = event_bus
        self._scan = orphan_mail_provider(tlon_paths, agent_info_provider, orphan_mail_days)

        self._health_scan_interval_seconds = health_scan_interval_seconds
        self._noisy_window_seconds = noisy_window_seconds
        self._noisy_threshold = noisy_threshold
        self._noisy_cooldown_seconds = noisy_cooldown_seconds

        self._windows: dict[str, deque[float]] = {}
        self._last_noisy_alert: dict[str, float] = {}

        self._subscription_id: str | None = None
        self._scan_task: asyncio.Task[None] | None = None

    async def initialize(self) -> None:
        if self._subscription_id is None:
            self._subscription_id = self._event_bus.subscribe(EventType.MAIL_NEW, self._on_mail_new)
        if self._scan_task is None:
            with bind_execution(None):
                self._scan_task = asyncio.create_task(self.run())
        logger.info("public_health_monitor_initialized")

    async def shutdown(self) -> None:
        if self._scan_task is not None:
            self._scan_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._scan_task
            self._scan_task = None
        if self._subscription_id is not None:
            self._event_bus.unsubscribe(self._subscription_id)
            self._subscription_id = None
        logger.info("public_health_monitor_shutdown")


    async def _on_mail_new(self, event: Event) -> None:
        try:
            await self._track_mail(event)
        except Exception as e:
            logger.warning("health_event_failed", event_type=event.type.value, error=str(e))

    async def _track_mail(self, event: Event) -> None:
        payload = event.payload
        from_address = _payload_value(payload, "from_address")
        agent_id = event.source or (str(from_address) if from_address else "unknown")

        now = time.monotonic()
        window = self._windows.setdefault(agent_id, deque())
        window.append(now)
        cutoff = now - self._noisy_window_seconds
        while window and window[0] < cutoff:
            window.popleft()

        mail_count = len(window)
        if mail_count <= self._noisy_threshold:
            return

        last_alert = self._last_noisy_alert.get(agent_id)
        if last_alert is not None and now - last_alert < self._noisy_cooldown_seconds:
            return
        self._last_noisy_alert[agent_id] = now

        logger.info(
            "agent_noisy_detected",
            agent_id=agent_id,
            mail_count=mail_count,
        )
        await self._event_bus.publish(
            Event(
                type=EventType.AGENT_NOISY,
                payload={
                    "agent_id": agent_id,
                    "window_seconds": self._noisy_window_seconds,
                    "mail_count": mail_count,
                },
                source="public_health_monitor",
            )
        )


    async def run(self) -> None:
        while True:
            await asyncio.sleep(self._health_scan_interval_seconds)
            try:
                await self.scan_and_report()
            except Exception as e:
                logger.error("orphan_scan_failed", error=str(e))

    async def scan_and_report(self) -> None:
        payload = await self.scan_orphan_mail()
        logger.info(
            "orphan_scan_completed",
            scanned_count=payload["scanned_count"],
            failed_members=payload["failed_members"],
            orphan_count=payload["orphan_count"],
        )
        await self._event_bus.publish(
            Event(
                type=EventType.MAIL_ORPHAN_SCAN,
                payload=payload,
                source="public_health_monitor",
            )
        )

    async def scan_orphan_mail(self) -> dict[str, Any]:
        return await self._scan()
