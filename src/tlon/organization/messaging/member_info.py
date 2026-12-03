from dataclasses import dataclass, field
from typing import Any


@dataclass
class MemberInfo:

    id: str
    name: str
    type: str
    metadata: dict[str, Any] = field(default_factory=dict)
