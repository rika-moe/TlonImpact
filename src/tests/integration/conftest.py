import asyncio
import contextlib
import logging
import os
import socket
import tempfile
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import aiohttp
import litellm
import pytest

from tests.process_helpers import ProcessTree
from tlon_foundation.paths import TlonPaths
from tlon_foundation.settings import Settings
from tlon_mail.store import MailStore
from tlon_server.application.gitea import GiteaFacade
from tlon_server.serverapp import ServerApp

SERVER_STARTUP_TIMEOUT = 45.0
SERVER_SHUTDOWN_TIMEOUT = 15.0
SERVER_TERMINATE_TIMEOUT = 10.0
SERVER_KILL_TIMEOUT = 5.0
logger = logging.getLogger(__name__)
TEST_MODEL_OUTPUT_TOKENS = 8192
TEST_MODEL_CONTEXT_WINDOW = 32768


@pytest.fixture(autouse=True)
def no_managed_gitea_containers(monkeypatch: pytest.MonkeyPatch) -> None:

    async def ensure_started(self: GiteaFacade) -> dict[str, object]:
        return {**self.status(), "state": "unavailable", "message": "test dependency omitted"}

    monkeypatch.setattr(GiteaFacade, "ensure_started", ensure_started)


@pytest.fixture(autouse=True)
def minimal_initial_society(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    if request.node.get_closest_marker("full_initial_society") is not None:
        return

    def skip_initial_members(paths: TlonPaths) -> int:
        return 0

    monkeypatch.setattr("tlon_server.runtime.bootstrap.seed_initial_society", skip_initial_members)


@pytest.fixture(autouse=True)
def fictional_model_capabilities(monkeypatch: pytest.MonkeyPatch) -> None:
    real_model_info = litellm.get_model_info

    def model_info(model: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        if model == "openai/gpt-test":
            return {
                "max_output_tokens": TEST_MODEL_OUTPUT_TOKENS,
                "max_input_tokens": TEST_MODEL_CONTEXT_WINDOW,
            }
        return real_model_info(model, *args, **kwargs)

    monkeypatch.setattr(litellm, "get_model_info", model_info)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


async def _wait_ready(
    base_url: str,
    proc: asyncio.subprocess.Process,
    server_output: Callable[[], str],
) -> None:
    deadline = asyncio.get_running_loop().time() + SERVER_STARTUP_TIMEOUT
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=2.0)) as session:
        while True:
            if proc.returncode is not None:
                raise RuntimeError(
                    f"tlon dream exited with {proc.returncode} during startup:\n{server_output()}"
                )
            try:
                async with session.get(f"{base_url}/health") as resp:
                    if resp.status == 200:
                        return
            except (aiohttp.ClientError, TimeoutError):
                pass
            if asyncio.get_running_loop().time() > deadline:
                raise TimeoutError(
                    f"tlon dream not ready within {SERVER_STARTUP_TIMEOUT}s:\n{server_output()}"
                )
            await asyncio.sleep(0.25)


async def _stop_server_process(
    tree: ProcessTree,
    drain: asyncio.Task[None],
    server_output: Callable[[], str],
) -> None:

    proc = tree.proc

    async def finish() -> None:
        await proc.wait()
        await drain

    tree.request_stop()
    finished = asyncio.create_task(finish())
    try:
        try:
            await asyncio.wait_for(asyncio.shield(finished), SERVER_TERMINATE_TIMEOUT)
        except TimeoutError:
            logger.warning("tlon dream pid=%s: shutdown pending; killing process group", proc.pid)
            tree.kill()
            try:
                await asyncio.wait_for(asyncio.shield(finished), SERVER_KILL_TIMEOUT)
            except TimeoutError as exc:
                raise TimeoutError(
                    f"tlon dream process group {proc.pid} did not close after forced termination; "
                    f"returncode={proc.returncode}, output_done={drain.done()}:\n{server_output()}"
                ) from exc
    finally:
        tree.kill()
        finished.cancel()
        drain.cancel()
        await asyncio.gather(finished, drain, return_exceptions=True)
        tree.close()


@asynccontextmanager
async def _run_server(
    extra_env: dict[str, str] | None = None,
    *,
    capture_output: list[str] | None = None,
) -> AsyncGenerator[tuple[str, Path]]:
    port = _free_port()
    output: list[str] = capture_output if capture_output is not None else []

    def _server_output() -> str:
        return "".join(output[-200:])

    with tempfile.TemporaryDirectory(prefix="tlon-smoke-") as tlon_home:
        argv = ["tlon", "dream", "--host", "127.0.0.1", "--rest-port", str(port)]
        code = (
            "import runpy, sys\n"
            "from tlon_server.application.gitea import GiteaFacade\n"
            "async def unavailable(self):\n"
            "    return {**self.status(), 'state': 'unavailable', "
            "'message': 'test dependency omitted'}\n"
            "GiteaFacade.ensure_started = unavailable\n"
            f"sys.argv = {argv!r}\n"
            "runpy.run_module('tlon_launcher.main', run_name='__main__')"
        )
        tree = await ProcessTree.start(
            code, env={**os.environ, "TLON_HOME": tlon_home, **(extra_env or {})}
        )
        proc = tree.proc

        async def _drain() -> None:
            assert proc.stdout is not None
            async for chunk in proc.stdout:
                output.append(chunk.decode("utf-8", errors="replace"))

        drain = asyncio.create_task(_drain())
        phase = "health probe"
        try:
            base_url = f"http://127.0.0.1:{port}"
            async with asyncio.timeout(SERVER_STARTUP_TIMEOUT):
                logger.info("tlon dream pid=%s: waiting for health at %s", proc.pid, base_url)
                await _wait_ready(base_url, proc, _server_output)
                phase = "identity initialization"
                await _initialize_identity(base_url)
            phase = "test body"
            yield base_url, Path(tlon_home)
        except BaseException:
            logger.error(
                "tlon dream pid=%s failed during %s (returncode=%s):\n%s",
                proc.pid,
                phase,
                proc.returncode,
                _server_output(),
            )
            raise
        finally:
            logger.info("tlon dream pid=%s: stopping process group", proc.pid)
            await _stop_server_process(tree, drain, _server_output)
            logger.info("tlon dream pid=%s: process group stopped and output drained", proc.pid)


@pytest.fixture
async def tlon_server() -> AsyncGenerator[tuple[str, Path]]:
    async with _run_server() as server:
        yield server


async def _wait_ready_http(base_url: str, start_task: asyncio.Task[None]) -> None:
    deadline = asyncio.get_running_loop().time() + SERVER_STARTUP_TIMEOUT
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=2.0)) as session:
        while True:
            if start_task.done():
                raise RuntimeError(
                    f"ServerApp.start() exited during startup: {start_task.exception()!r}"
                )
            try:
                async with session.get(f"{base_url}/health") as resp:
                    if resp.status == 200:
                        return
            except (aiohttp.ClientError, TimeoutError):
                pass
            if asyncio.get_running_loop().time() > deadline:
                raise TimeoutError(
                    f"in-process ServerApp not ready within {SERVER_STARTUP_TIMEOUT}s"
                )
            await asyncio.sleep(0.05)


@asynccontextmanager
async def _run_inprocess(
    extra_env: dict[str, str] | None = None,
) -> AsyncGenerator[tuple[str, Path]]:
    port = _free_port()
    with (
        tempfile.TemporaryDirectory(prefix="tlon-inproc-") as tlon_home,
        pytest.MonkeyPatch.context() as mp,
    ):
        for key, value in (extra_env or {}).items():
            mp.setenv(key, value)
        app = ServerApp(
            host="127.0.0.1",
            rest_port=port,
            tlon_paths=TlonPaths(home=Path(tlon_home)),
            settings=Settings.from_env(),
        )
        await app.initialize()
        start_task = asyncio.create_task(app.start())
        base_url = f"http://127.0.0.1:{port}"
        try:
            await _wait_ready_http(base_url, start_task)
            await _initialize_identity(base_url)
            yield base_url, Path(tlon_home)
        finally:
            try:
                await asyncio.wait_for(app.shutdown(), timeout=SERVER_SHUTDOWN_TIMEOUT)
            finally:
                if not start_task.done():
                    start_task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await start_task


@pytest.fixture
async def inproc_server() -> AsyncGenerator[tuple[str, Path]]:
    async with _run_inprocess() as server:
        yield server


async def _assert_delivered(tlon_home: Path, member_id: str, token: str) -> None:
    assert any(token in mail["content"] for mail in _read_inbox(tlon_home, member_id))


def _read_inbox(tlon_home: Path, member_id: str) -> list[dict[str, Any]]:
    store = MailStore(TlonPaths(home=tlon_home).mail_database_file())
    return [mail.to_dict() for mail in store.mails(member_id)]


def _find_inbox_mail(tlon_home: Path, member_id: str, token: str) -> dict[str, Any]:
    for mail in _read_inbox(tlon_home, member_id):
        if token in mail.get("content", ""):
            return mail
    raise AssertionError(f"no mail with token {token!r} in {member_id}'s inbox")


WEBUI_HEADERS = {"X-Tlon-WebUI": "1"}


async def _initialize_identity(base_url: str) -> None:
    async with aiohttp.ClientSession(
        headers=WEBUI_HEADERS, timeout=aiohttp.ClientTimeout(total=10.0)
    ) as http:
        async with http.get(f"{base_url}/identity") as response:
            assert response.status == 200
            identity = await response.json()
        if identity["username"] is None:
            async with http.post(f"{base_url}/identity", json={"username": "alice"}) as response:
                assert response.status == 201
        async with http.get(f"{base_url}/inbox") as response:
            assert response.status == 200


async def _send_mail(
    http: aiohttp.ClientSession,
    base_url: str,
    content: str,
    *,
    to: list[str],
    cc: list[str] | None = None,
    subject: str = "",
    reply_to: str | None = None,
    thread_id: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    from uuid import uuid4

    body: dict[str, Any] = {
        "content": content,
        "to": to,
        "subject": subject,
        "request_id": request_id or uuid4().hex,
    }
    if cc is not None:
        body["cc"] = cc
    if reply_to is not None:
        body["in_reply_to"] = reply_to
    if thread_id is not None:
        body["thread_id"] = thread_id
    async with http.post(f"{base_url}/messages", json=body) as response:
        receipt = await response.json()
        assert response.status == 202, receipt
        return dict(receipt)


def _register_human(home: Path, username: str) -> None:
    MailStore(TlonPaths(home=home).mail_database_file()).register_member(f"human:{username}")
