from typing import Any, TypedDict

from tlon_mail.mail import Mail, address_for_member


class SelfEnv(TypedDict):

    id: str
    name: str
    address: str


def entry_env(payload: Any, *, member_id: str, name: str) -> dict[str, Any]:
    mail = payload.get("mail") if isinstance(payload, dict) else None
    return {
        "msg": _materialize(mail),
        "event": _materialize(payload),
        "self": self_env(member_id, name),
    }


def self_env(member_id: str, name: str) -> SelfEnv:
    return {"id": member_id, "name": name, "address": address_for_member(member_id)}


def _materialize(value: Any) -> Any:
    if isinstance(value, Mail):
        return _materialize(value.to_dict())
    if isinstance(value, dict):
        return {key: _materialize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_materialize(item) for item in value]
    return value
