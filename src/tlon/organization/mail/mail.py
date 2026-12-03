import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

MAIL_DOMAIN = "tlon.internal"
POSTMASTER_ADDRESS = f"postmaster@{MAIL_DOMAIN}"

HUMAN_ID_PREFIX = "human:"


def is_mail_address(value: str) -> bool:
    local, sep, domain = value.partition("@")
    return bool(sep) and bool(local) and bool(domain) and "@" not in domain


def is_external_address(address: str) -> bool:
    _, _, domain = address.partition("@")
    return domain != MAIL_DOMAIN


def address_for_member(member_id: str) -> str:
    local = (
        member_id[len(HUMAN_ID_PREFIX) :] if member_id.startswith(HUMAN_ID_PREFIX) else member_id
    )
    return f"{local}@{MAIL_DOMAIN}"


def member_id_for_address(address: str) -> str | None:
    if not is_mail_address(address):
        return None
    local, _, domain = address.partition("@")
    if domain != MAIL_DOMAIN:
        return None
    return local


def _dedup(addresses: list[str]) -> list[str]:
    return list(dict.fromkeys(addresses))


@dataclass
class Mail:

    id: str
    from_address: str
    to: list[str]
    cc: list[str]
    subject: str | None
    content: str
    in_reply_to: str | None
    thread_id: str
    forward_of: str | None
    timestamp: str
    endorsing: str | None = None

    @classmethod
    def create(
        cls,
        from_address: str,
        content: str,
        to: list[str] | None = None,
        cc: list[str] | None = None,
        subject: str | None = None,
        in_reply_to: str | None = None,
        thread_id: str | None = None,
        forward_of: str | None = None,
        endorsing: str | None = None,
    ) -> "Mail":
        if not content.strip():
            raise ValueError("Mail content must not be empty")

        to = _dedup(to or [])
        cc = _dedup(cc or [])
        if not to and not cc:
            raise ValueError("Mail must have at least one recipient in to or cc")

        for address in [from_address, *to, *cc]:
            if not is_mail_address(address):
                raise ValueError(f"Invalid mail address: {address!r}")

        mail_id = uuid.uuid4().hex
        return cls(
            id=mail_id,
            from_address=from_address,
            to=to,
            cc=cc,
            subject=subject,
            content=content,
            in_reply_to=in_reply_to,
            thread_id=thread_id or mail_id,
            forward_of=forward_of,
            endorsing=endorsing,
            timestamp=datetime.now(UTC).isoformat(),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "from_address": self.from_address,
            "to": self.to,
            "cc": self.cc,
            "subject": self.subject,
            "content": self.content,
            "in_reply_to": self.in_reply_to,
            "thread_id": self.thread_id,
            "forward_of": self.forward_of,
            "endorsing": self.endorsing,
            "timestamp": self.timestamp,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Mail":
        return cls(
            id=data["id"],
            from_address=data["from_address"],
            to=list(data.get("to") or []),
            cc=list(data.get("cc") or []),
            subject=data.get("subject"),
            content=data["content"],
            in_reply_to=data.get("in_reply_to"),
            thread_id=data.get("thread_id") or data["id"],
            forward_of=data.get("forward_of"),
            timestamp=data["timestamp"],
            endorsing=data.get("endorsing"),
        )

    def involves(self, address: str) -> bool:
        return address == self.from_address or address in self.to or address in self.cc
