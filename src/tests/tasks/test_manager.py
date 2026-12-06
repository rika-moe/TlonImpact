import shutil
import tempfile

from tlon_foundation.paths import TlonPaths
from tlon_members.tasks.manager import TaskManager
from tlon_members.tasks.models import TaskStatus


class TestTaskManager:

    def setup_method(self):
        self.temp_dir = tempfile.mkdtemp()
        self._paths = TlonPaths(home=self.temp_dir)
        self.manager = TaskManager(agent_id="test-agent", tlon_paths=self._paths)

    def teardown_method(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_create_task(self):
        task = self.manager.create_task("Test Task", "Description")

        assert task.id == "t-001"
        assert task.title == "Test Task"
        assert task.status == TaskStatus.TODO
        assert "t-001" in self.manager.tasks

    def test_create_multiple_tasks(self):
        task1 = self.manager.create_task("Task 1")
        task2 = self.manager.create_task("Task 2")
        task3 = self.manager.create_task("Task 3")

        assert task1.id == "t-001"
        assert task2.id == "t-002"
        assert task3.id == "t-003"

    def test_get_task(self):
        created = self.manager.create_task("Test")
        retrieved = self.manager.get_task("t-001")

        assert retrieved is not None
        assert retrieved.id == created.id

    def test_get_task_not_found(self):
        task = self.manager.get_task("non-existent")

        assert task is None

    def test_list_tasks(self):
        self.manager.create_task("Task 1")
        self.manager.create_task("Task 2")

        tasks = self.manager.list_tasks()

        assert len(tasks) == 2

    def test_list_tasks_with_filter(self):
        self.manager.create_task("Task 1")
        task2 = self.manager.create_task("Task 2")
        self.manager.start_task(task2.id)

        todo_tasks = self.manager.list_tasks("todo")
        doing_tasks = self.manager.list_tasks("doing")

        assert len(todo_tasks) == 1
        assert len(doing_tasks) == 1

    def test_start_task(self):
        task = self.manager.create_task("Test")

        started, paused = self.manager.start_task(task.id)

        assert started.status == TaskStatus.DOING
        assert paused is None

    def test_start_task_auto_pause(self):
        task1 = self.manager.create_task("Task 1")
        task2 = self.manager.create_task("Task 2")

        self.manager.start_task(task1.id)
        started, paused = self.manager.start_task(task2.id)

        assert started.id == task2.id
        assert paused.id == task1.id
        assert self.manager.get_task(task1.id).status == TaskStatus.PAUSED

    def test_pause_task(self):
        task = self.manager.create_task("Test")
        self.manager.start_task(task.id)

        paused = self.manager.pause_task(task.id)

        assert paused.status == TaskStatus.PAUSED
        assert paused.pause_count == 1

    def test_complete_task(self):
        task = self.manager.create_task("Test")
        self.manager.start_task(task.id)

        completed = self.manager.complete_task(task.id, "Result!")

        assert completed.status == TaskStatus.DONE
        assert completed.result == "Result!"

    def test_remove_task(self):
        task = self.manager.create_task("Test")
        self.manager.start_task(task.id)
        self.manager.complete_task(task.id)

        removed = self.manager.remove_task(task.id)

        assert removed is not None
        assert task.id not in self.manager.tasks

    def test_remove_task_not_done(self):
        task = self.manager.create_task("Test")

        removed = self.manager.remove_task(task.id)

        assert removed is None
        assert task.id in self.manager.tasks

    def test_get_current_task_doing(self):
        task = self.manager.create_task("Test")
        self.manager.start_task(task.id)

        current = self.manager.get_current_task()

        assert current is not None
        assert current.id == task.id

    def test_get_current_task_paused(self):
        task = self.manager.create_task("Test")
        self.manager.start_task(task.id)
        self.manager.pause_task(task.id)

        current = self.manager.get_current_task()

        assert current is not None
        assert current.id == task.id

    def test_get_stats(self):
        self.manager.create_task("Task 1")
        task2 = self.manager.create_task("Task 2")
        self.manager.start_task(task2.id)

        stats = self.manager.get_stats()

        assert stats["total"] == 2
        assert stats["todo"] == 1
        assert stats["doing"] == 1
        assert stats["paused"] == 0
        assert stats["done"] == 0

    def test_save_and_load(self):
        task = self.manager.create_task("Test")
        self.manager.start_task(task.id)

        self.manager.save()

        new_manager = TaskManager(agent_id="test-agent", tlon_paths=self._paths)
        new_manager.load()

        assert len(new_manager.tasks) == 1
        loaded = new_manager.get_task("t-001")
        assert loaded.title == "Test"
        assert loaded.status == TaskStatus.DOING

    def test_clear(self):
        self.manager.create_task("Task 1")
        self.manager.create_task("Task 2")

        self.manager.clear()

        assert len(self.manager.tasks) == 0
        assert self.manager._counter == 0
