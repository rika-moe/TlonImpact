from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any


class TaskStatus(StrEnum):

    TODO = "todo"
    DOING = "doing"
    PAUSED = "paused"
    DONE = "done"


@dataclass
class Task:

    id: str
    title: str
    description: str = ""
    status: TaskStatus = TaskStatus.TODO

    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    started_at: str | None = None
    paused_at: str | None = None
    completed_at: str | None = None

    result: str = ""
    pause_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["status"] = self.status.value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Task":
        if "status" in data and isinstance(data["status"], str):
            data["status"] = TaskStatus(data["status"])
        return cls(**data)

    def start(self) -> None:
        if self.status == TaskStatus.TODO:
            self.started_at = datetime.now(UTC).isoformat()
        elif self.status == TaskStatus.PAUSED:
            pass
        self.status = TaskStatus.DOING
        self.paused_at = None

    def pause(self) -> None:
        if self.status == TaskStatus.DOING:
            self.status = TaskStatus.PAUSED
            self.paused_at = datetime.now(UTC).isoformat()
            self.pause_count += 1

    def complete(self, result: str = "") -> None:
        self.status = TaskStatus.DONE
        self.completed_at = datetime.now(UTC).isoformat()
        if result:
            self.result = result

    def get_duration_minutes(self) -> int | None:
        if not self.completed_at or not self.started_at:
            return None

        start = datetime.fromisoformat(self.started_at)
        end = datetime.fromisoformat(self.completed_at)
        return int((end - start).total_seconds() / 60)

    def __str__(self) -> str:
        status_emoji = {
            TaskStatus.TODO: "⏳",
            TaskStatus.DOING: "🔄",
            TaskStatus.PAUSED: "⏸️",
            TaskStatus.DONE: "✅",
        }.get(self.status, "❓")

        return f"[{status_emoji}] {self.id}: {self.title}"

    def __hash__(self) -> int:
        return hash(self.id)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Task):
            return NotImplemented
        return self.id == other.id
