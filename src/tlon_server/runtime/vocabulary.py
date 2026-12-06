import re
from typing import Any

from tlon_server.runtime.operations.definitions import host_operation_definitions
from tlosure.builtins import (
    ARITHMETIC_BUILTINS,
    CORE_BUILTINS,
    Builtin,
    EvalError,
)
from tlosure.edn import Keyword


def _builtin_from(env: dict[str, Any], msg: Any, address: Any) -> bool:
    return isinstance(msg, dict) and isinstance(address, str) and msg.get("from_address") == address


def _builtin_content_matches(env: dict[str, Any], target: Any, pattern: Any) -> bool:
    if target is None:
        return False
    if isinstance(target, dict):
        content = target.get("content")
        if not isinstance(content, str):
            raise EvalError("content-matches? mail record content must be a string")
    elif type(target) is str:
        content = target
    else:
        raise EvalError(f"content-matches? expects a mail or string, got {type(target).__name__}")
    if not isinstance(pattern, str):
        raise EvalError(f"content-matches? pattern must be a string, got {type(pattern).__name__}")
    try:
        return re.search(pattern, content) is not None
    except re.error as e:
        raise EvalError(f"content-matches? invalid regex {pattern!r}: {e}") from e




def _mail_field(env: dict[str, Any], mail: Any, field: Any) -> Any:
    fields = {
        "id": "id",
        "from": "from_address",
        "to": "to",
        "cc": "cc",
        "subject": "subject",
        "content": "content",
        "timestamp": "timestamp",
        "thread-id": "thread_id",
        "in-reply-to": "in_reply_to",
        "forward-of": "forward_of",
        "endorsing": "endorsing",
    }
    if not isinstance(field, Keyword) or str(field) not in fields:
        raise EvalError(f"mail-field: unknown field {field!r}")
    if mail is None:
        return None
    if not isinstance(mail, dict):
        raise EvalError("mail-field expects a materialized mail record or nil")
    return mail.get(fields[str(field)])


SCRIPT_BUILTINS: dict[str, Builtin] = {
    **CORE_BUILTINS,
    **ARITHMETIC_BUILTINS,
    "mail-field": Builtin(_mail_field, pure=True),
    "from?": Builtin(_builtin_from, pure=True),
    "content-matches?": Builtin(_builtin_content_matches, pure=True),
}




def _unavailable_operation(_env: dict[str, Any], *args: Any) -> Any:
    raise EvalError("Operation unavailable for this member")


def make_member_builtins() -> dict[str, Builtin]:
    builtins: dict[str, Builtin] = {
        **{
            operation.name: Builtin(fn=_unavailable_operation, pure=False)
            for operation in host_operation_definitions()
        },
        **SCRIPT_BUILTINS,
        "tool-execute": Builtin(_unavailable_operation, pure=False),
    }
    return builtins
