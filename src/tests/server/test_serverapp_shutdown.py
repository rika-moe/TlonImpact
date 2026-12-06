import asyncio
from pathlib import Path
from typing import cast

from tlon_foundation.events.event import Event, EventType
from tlon_foundation.paths import TlonPaths
from tlon_server.bootstrap import Runtime
from tlon_server.serverapp import ServerApp


class _StubEventBus:
    def __init__(self) -> None:
        self.published: list[EventType] = []

    async def publish(self, event: Event) -> None:
        self.published.append(event.type)


class _StubRuntime:
    def __init__(self) -> None:
        self.event_bus = _StubEventBus()
        self.shutdown_count = 0

    async def shutdown(self) -> None:
        self.shutdown_count += 1


def _started_app(tmp_path: Path) -> tuple[ServerApp, _StubRuntime]:
    app = ServerApp(tlon_paths=TlonPaths(tmp_path))
    runtime = _StubRuntime()
    app._runtime = cast(Runtime, runtime)
    app._running = True
    return app, runtime


async def test_shutdown_is_idempotent(tmp_path: Path) -> None:
    app, runtime = _started_app(tmp_path)

    await app.shutdown()
    await app.shutdown()

    assert runtime.event_bus.published == [EventType.SYSTEM_SHUTDOWN]
    assert runtime.shutdown_count == 1


async def test_concurrent_shutdown_tasks_run_teardown_once(tmp_path: Path) -> None:
    app, runtime = _started_app(tmp_path)

    await asyncio.gather(app.shutdown(), app.shutdown())

    assert runtime.event_bus.published == [EventType.SYSTEM_SHUTDOWN]
    assert runtime.shutdown_count == 1


async def test_shutdown_before_initialize_is_a_noop(tmp_path: Path) -> None:
    app = ServerApp(tlon_paths=TlonPaths(tmp_path))

    await app.shutdown()

    assert app._shutdown_started
