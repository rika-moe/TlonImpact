import asyncio
from collections.abc import Callable
from typing import Any

from tlon.agents.mail_stats import collect_mail_stats
from tlon.observability.ports import ReputationProvider
from tlon.organization.mail.mail import HUMAN_ID_PREFIX, address_for_member
from tlon.organization.mail.mailbox import Mailbox
from tlon_foundation.paths import TlonPaths

TOP_ENDORSED_CAP = 5


async def collect_reputation(
    agent_id: str,
    *,
    tlon_paths: TlonPaths,
    member_ids: list[str],
) -> dict[str, Any]:
    own_address = address_for_member(agent_id)

    given = 0
    given = sum(
        1
        for mail in await Mailbox(tlon_paths.mail_database_file(), agent_id).sent()
        if mail.endorsing
    )

    received: set[tuple[str, str]] = set()
    endorsers_by_mail: dict[str, set[str]] = {}
    subject_by_mail: dict[str, str | None] = {}
    for member_id in member_ids:
        mailbox = Mailbox(tlon_paths.mail_database_file(), member_id)
        for mail in await mailbox.sent():
            if not mail.endorsing:
                continue
            endorsed = await mailbox.find(mail.endorsing)
            if endorsed is None or endorsed.from_address != own_address:
                continue
            received.add((member_id, mail.endorsing))
            endorsers_by_mail.setdefault(mail.endorsing, set()).add(member_id)
            subject_by_mail.setdefault(mail.endorsing, endorsed.subject)

    top_endorsed = [
        {
            "mail_id": mail_id,
            "subject": subject_by_mail.get(mail_id),
            "endorsers": len(endorsers),
        }
        for mail_id, endorsers in sorted(
            endorsers_by_mail.items(),
            key=lambda item: len(item[1]),
            reverse=True,
        )[:TOP_ENDORSED_CAP]
    ]

    stats = await collect_mail_stats(agent_id, tlon_paths=tlon_paths)
    correspondents = stats["correspondents"]
    threads_initiated = sum(c["threads_initiated"] for c in correspondents.values())
    threads_replied = sum(c["threads_replied"] for c in correspondents.values())
    latencies = [
        c["avg_first_reply_seconds"]
        for c in correspondents.values()
        if c["avg_first_reply_seconds"] is not None
    ]
    mail_behavior = {
        "total_sent": stats["total_sent"],
        "total_received": stats["total_received"],
        "reply_rate": (threads_replied / threads_initiated if threads_initiated else None),
        "avg_first_reply_seconds": (sum(latencies) / len(latencies) if latencies else None),
    }

    return {
        "member_id": agent_id.removeprefix(HUMAN_ID_PREFIX),
        "address": own_address,
        "endorsements_given": given,
        "endorsements_received": len(received),
        "top_endorsed_mails": top_endorsed,
        "mail_behavior": mail_behavior,
    }


def reputation_provider(
    tlon_paths: TlonPaths,
    member_ids: Callable[[], list[str]],
) -> ReputationProvider:

    async def collect(member_id: str) -> dict[str, Any]:
        roster = await asyncio.to_thread(member_ids)
        owner = member_id
        if member_id not in roster and f"{HUMAN_ID_PREFIX}{member_id}" in roster:
            owner = f"{HUMAN_ID_PREFIX}{member_id}"
        return await collect_reputation(owner, tlon_paths=tlon_paths, member_ids=roster)

    return collect
