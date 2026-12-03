from dataclasses import dataclass
from typing import Any


@dataclass
class ToolResult:

    success: bool
    data: Any
    error: str = ""
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "data": self.data,
            "error": self.error,
            "message": self.message,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ToolResult":
        return cls(
            success=bool(data["success"]),
            data=data.get("data"),
            error=data.get("error", ""),
            message=data.get("message", ""),
        )
