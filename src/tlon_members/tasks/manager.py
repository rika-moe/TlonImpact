import json
import os
import tempfile
from copy import deepcopy

from tlon_foundation.paths import TlonPaths

from .models import Task, TaskStatus


class TaskManager:

    def __init__(self, agent_id: str, tlon_paths: TlonPaths) -> None:
        self.agent_id = agent_id
        self.tasks: dict[str, Task] = {}
        self._counter = 0
        self._needs_reload = False
        self._storage_path = tlon_paths.agent_tasks_file(agent_id)

    def _ensure_current(self) -> None:
        if self._needs_reload:
            self.load()

    def _commit(self, tasks: dict[str, Task], counter: int) -> None:
        lines = [json.dumps(task.to_dict(), ensure_ascii=False) for task in tasks.values()]
        try:
            self._write_lines(lines)
        except BaseException:
            self._needs_reload = True
            self.load()
            raise
        self.tasks = tasks
        self._counter = counter

    def create_task(self, title: str, description: str = "") -> Task:
        self._ensure_current()
        counter = self._counter + 1
        task = Task(id=f"t-{counter:03d}", title=title, description=description)
        tasks = deepcopy(self.tasks)
        tasks[task.id] = task
        self._commit(tasks, counter)
        return deepcopy(task)

    def get_task(self, task_id: str) -> Task | None:
        self._ensure_current()
        return deepcopy(self.tasks.get(task_id))

    def list_tasks(self, status_filter: str | None = None) -> list[Task]:
        self._ensure_current()
        tasks = deepcopy(list(self.tasks.values()))

        if status_filter:
            tasks = [t for t in tasks if t.status.value == status_filter]

        tasks.sort(key=lambda t: t.created_at)
        return tasks

    def get_current_task(self) -> Task | None:
        self._ensure_current()
        for task in self.tasks.values():
            if task.status == TaskStatus.DOING:
                return deepcopy(task)

        paused_tasks = [t for t in self.tasks.values() if t.status == TaskStatus.PAUSED]
        if paused_tasks:
            paused_tasks.sort(key=lambda t: t.paused_at or "", reverse=True)
            return deepcopy(paused_tasks[0])

        return None

    def start_task(self, task_id: str) -> tuple[Task | None, Task | None]:
        self._ensure_current()
        tasks = deepcopy(self.tasks)
        task = tasks.get(task_id)
        if task is None:
            return None, None
        paused = None
        for current in tasks.values():
            if current.status == TaskStatus.DOING:
                current.pause()
                paused = current
                break
        task.start()
        self._commit(tasks, self._counter)
        return deepcopy(task), deepcopy(paused)

    def pause_task(self, task_id: str, reason: str = "") -> Task | None:
        self._ensure_current()
        tasks = deepcopy(self.tasks)
        task = tasks.get(task_id)
        if task is None:
            return None
        if task.status == TaskStatus.DOING:
            task.pause()
            if reason:
                task.description = f"{task.description}\n[Paused] {reason}".strip()
            self._commit(tasks, self._counter)
        return deepcopy(task)

    def complete_task(self, task_id: str, result: str = "") -> Task | None:
        self._ensure_current()
        tasks = deepcopy(self.tasks)
        task = tasks.get(task_id)
        if task is None:
            return None
        task.complete(result)
        self._commit(tasks, self._counter)
        return deepcopy(task)

    def remove_task(self, task_id: str) -> Task | None:
        self._ensure_current()
        task = self.tasks.get(task_id)
        if task is None or task.status != TaskStatus.DONE:
            return None
        tasks = deepcopy(self.tasks)
        del tasks[task_id]
        self._commit(tasks, self._counter)
        return deepcopy(task)

    def get_stats(self) -> dict[str, int]:
        self._ensure_current()
        return {
            "total": len(self.tasks),
            "todo": sum(1 for t in self.tasks.values() if t.status == TaskStatus.TODO),
            "doing": sum(1 for t in self.tasks.values() if t.status == TaskStatus.DOING),
            "paused": sum(1 for t in self.tasks.values() if t.status == TaskStatus.PAUSED),
            "done": sum(1 for t in self.tasks.values() if t.status == TaskStatus.DONE),
        }

    def save(self) -> None:
        self._ensure_current()
        self._commit(deepcopy(self.tasks), self._counter)

    def _write_lines(self, lines: list[str]) -> None:
        self._storage_path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(dir=self._storage_path.parent, prefix=".tasks-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write("\n".join(lines) + ("\n" if lines else ""))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self._storage_path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def load(self) -> None:
        self._needs_reload = True
        tasks: dict[str, Task] = {}
        counter = 0
        if self._storage_path.exists():
            for line in self._read_lines():
                task = Task.from_dict(json.loads(line))
                tasks[task.id] = task
                counter = max(counter, int(task.id.split("-")[1]))
        self.tasks = tasks
        self._counter = counter
        self._needs_reload = False

    def _read_lines(self) -> list[str]:
        with open(self._storage_path, encoding="utf-8") as f:
            return [line.strip() for line in f if line.strip()]

    def clear(self) -> None:
        self._ensure_current()
        self._commit({}, 0)
