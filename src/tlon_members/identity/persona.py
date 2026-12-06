import hashlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tlon_foundation.logger import get_logger
from tlon_foundation.paths import TlonPaths
from tlon_members.ledger import LedgerWriter
from tlon_operations.schema import InputError

logger = get_logger(__name__)

PERSONA_FILES = ("identity", "soul")


class PersonaService:

    def __init__(self, tlon_paths: TlonPaths, agent_id: str) -> None:
        self._tlon_paths = tlon_paths
        self._agent_id = agent_id

    def _resolve(self, file: str) -> tuple[Path, str]:
        if file == "identity":
            return self._tlon_paths.agent_identity_file(self._agent_id), "IDENTITY.md"
        return self._tlon_paths.agent_soul_file(self._agent_id), "SOUL.md"

    async def update(self, **kwargs: Any) -> dict[str, Any]:
        file = str(kwargs.get("file") or "").strip()
        if file not in PERSONA_FILES:
            raise InputError(
                f"file 必须是 {' / '.join(PERSONA_FILES)} 之一；RULES.md 不可自改（找人类）"
            )
        content = kwargs.get("content")
        if not isinstance(content, str) or not content.strip():
            raise InputError("content 为空：全文替换要求给出完整的新内容（去空白后不能为空）")

        path, display_name = self._resolve(file)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        content_bytes = content.encode("utf-8")
        ledger_note = await self._record_audit(file, content_bytes)
        return {
            "file": file,
            "path": display_name,
            "bytes": len(content_bytes),
            "message": f"已更新你的 {display_name}（{len(content)} 字符）。注意：本次会话的系统提示仍是旧版本——你此刻仍带着旧人格思考，改动在下一次组装生效{ledger_note}",
        }

    async def _record_audit(self, file: str, content_bytes: bytes) -> str:
        record = {
            "ts": datetime.now(UTC).isoformat(),
            "event": "persona_update",
            "agent_id": self._agent_id,
            "file": file,
            "sha256": hashlib.sha256(content_bytes).hexdigest(),
            "bytes": len(content_bytes),
        }
        try:
            await LedgerWriter(self._tlon_paths.agent_ledger_file(self._agent_id)).append(record)
        except Exception as e:
            logger.error(
                "persona_ledger_append_failed", agent_id=self._agent_id, file=file, error=str(e)
            )
            return "（警告：留痕失败，本次修改未记账）"
        return ""
