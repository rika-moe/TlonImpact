from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class StartRequest:

    agent_id: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {"agent_id": self.agent_id, "reason": self.reason}


@dataclass(frozen=True)
class StopRequest:

    agent_id: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {"agent_id": self.agent_id, "reason": self.reason}
