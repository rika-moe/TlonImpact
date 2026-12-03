import asyncio
import io
import posixpath
import stat as stat_module
import tarfile
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

import docker
from docker.errors import APIError, ImageNotFound, NotFound
from docker.models.containers import Container
from docker.utils import parse_bytes

from tlon.base.config import DockerRuntimeConfig
from tlon.base.logger import get_logger
from tlon.base.paths import TlonPaths
from tlon.sandbox.author_files import author_mounts, author_root, is_author_path
from tlon.sandbox.device import ExecutionResult
from tlon.sandbox.docker_client import create_docker_client
from tlon.sandbox.gitea_access import GiteaAccessProvider
from tlon.sandbox.gitea_image import ensure_gitea_image, execution_environment

logger = get_logger(__name__)

_T = TypeVar("_T")

AGENT_HOME_CONTAINER_PATH = "/tlon-home"

TMPFS_MOUNTS: dict[str, str] = {"/tmp": "rw,nosuid,nodev,size=64m"}

CPU_PERIOD = 100000

EXEC_NAME_MARKER = "-exec-"


@dataclass(frozen=True)
class _ContainerSpec:

    image: str
    binds: frozenset[str]
    memory_bytes: int
    cpu_period: int
    cpu_quota: int
    network_mode: str
    read_only: bool
    tmpfs: dict[str, str]


def _container_mismatches(attrs: dict[str, Any], expected: _ContainerSpec) -> list[str]:
    config = attrs.get("Config") or {}
    host_config = attrs.get("HostConfig") or {}
    mismatches: list[str] = []
    if config.get("Image") != expected.image:
        mismatches.append("image")
    if set(host_config.get("Binds") or []) != expected.binds:
        mismatches.append("binds")
    if (host_config.get("Memory") or 0) != expected.memory_bytes:
        mismatches.append("mem_limit")
    if (host_config.get("CpuPeriod") or 0) != expected.cpu_period or (
        host_config.get("CpuQuota") or 0
    ) != expected.cpu_quota:
        mismatches.append("cpu")
    if host_config.get("NetworkMode") != expected.network_mode:
        mismatches.append("network_mode")
    if bool(host_config.get("ReadonlyRootfs")) != expected.read_only:
        mismatches.append("read_only")
    if (host_config.get("Tmpfs") or {}) != expected.tmpfs:
        mismatches.append("tmpfs")
    return mismatches


def _container_matches(attrs: dict[str, Any], expected: _ContainerSpec) -> bool:
    return not _container_mismatches(attrs, expected)


class DockerRuntime:

    def __init__(
        self,
        config: DockerRuntimeConfig,
        agent_id: str,
        tlon_paths: TlonPaths,
        *,
        gitea_access: GiteaAccessProvider | None = None,
    ) -> None:
        self.config = config
        self._gitea_access = gitea_access
        self.agent_id = agent_id
        self._paths = tlon_paths
        self.container_name = f"tlon-agent-{agent_id}"
        self.client = self._create_client()
        self.container: Container | None = None
        self._closed = False
        self._execution_image: str | None = None

    def _create_client(self) -> docker.DockerClient:
        return create_docker_client()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.client.close()

    async def prepare(self) -> None:
        if (
            self.config.level != "L2"
            or self.config.network_mode != "gitea"
            or self._execution_image is not None
        ):
            return
        stop = threading.Event()
        building = asyncio.create_task(
            asyncio.to_thread(ensure_gitea_image, self.client, stop=stop)
        )
        try:
            self._execution_image = await asyncio.shield(building)
        except asyncio.CancelledError:
            stop.set()
            while not building.done():
                with suppress(Exception, asyncio.CancelledError):
                    await asyncio.shield(building)
            with suppress(Exception):
                building.result()
            raise

    async def ensure_running(self) -> None:
        await self.prepare()
        try:
            container = await asyncio.to_thread(self.client.containers.get, self.container_name)
        except NotFound:
            logger.info("container_creation", container_name=self.container_name)
            await self._create_container()
            return

        mismatches = _container_mismatches(container.attrs, self._expected_spec())
        if mismatches:
            logger.info(
                "container_config_drift",
                container_name=self.container_name,
                dimensions=mismatches,
            )
            await asyncio.to_thread(container.remove, force=True)
            self.container = None
            await self._create_container()
            return

        self.container = container

    def _expected_spec(self) -> _ContainerSpec:
        binds = frozenset(
            f"{host}:{mount['bind']}:{mount['mode']}" for host, mount in self._bind_mounts().items()
        )
        return _ContainerSpec(
            image=self.config.image,
            binds=binds,
            memory_bytes=int(parse_bytes(self.config.memory_limit)),
            cpu_period=CPU_PERIOD,
            cpu_quota=int(self.config.cpu_limit * CPU_PERIOD),
            network_mode="none"
            if self.config.network_mode == "gitea"
            else self.config.network_mode,
            read_only=True,
            tmpfs=dict(TMPFS_MOUNTS),
        )

    def _bind_mounts(self) -> dict[str, dict[str, str]]:
        workspace = self._paths.agent_workspace_dir(self.agent_id)
        agent_home = self._paths.agent_dir(self.agent_id)
        return {
            str(workspace): {
                "bind": self.config.working_dir,
                "mode": "rw",
            },
            str(agent_home): {
                "bind": AGENT_HOME_CONTAINER_PATH,
                "mode": "ro",
            },
            **{
                str(source): {"bind": target, "mode": "ro"}
                for target, source in author_mounts(self.config.working_dir).items()
            },
        }

    def _container_kwargs(
        self, *, name: str, command: list[str], working_dir: str | None = None
    ) -> dict[str, Any]:
        volumes = self._bind_mounts()
        for host_dir in volumes:
            Path(host_dir).mkdir(parents=True, exist_ok=True)
        return {
            "image": self.config.image,
            "name": name,
            "command": command,
            "working_dir": working_dir or self.config.working_dir,
            "volumes": volumes,
            "mem_limit": self.config.memory_limit,
            "cpu_period": CPU_PERIOD,
            "cpu_quota": int(self.config.cpu_limit * CPU_PERIOD),
            "network_mode": "none"
            if self.config.network_mode == "gitea"
            else self.config.network_mode,
            "read_only": True,
            "tmpfs": dict(TMPFS_MOUNTS),
        }

    async def _create_container(self) -> None:
        image = self.config.image

        try:
            await asyncio.to_thread(self.client.images.get, image)
            logger.debug("image_found", image=image)
        except ImageNotFound:
            logger.info("image_pull", image=image)
            await asyncio.to_thread(self.client.images.pull, image)
            logger.info("image_pulled", image=image)

        logger.info("container_run", container_name=self.container_name, image=image)

        self.container = await asyncio.to_thread(
            self.client.containers.create,
            **self._container_kwargs(name=self.container_name, command=["sleep", "infinity"]),
        )

        logger.info("container_created", container_name=self.container_name)

    @contextmanager
    def _execution_phase(self, phase: str, container_name: str) -> Iterator[None]:
        started = time.monotonic()
        fields = {"agent_id": self.agent_id, "container_name": container_name, "phase": phase}
        logger.info("execution_container_phase_started", **fields)
        outcome = "completed"
        error_type = ""
        try:
            yield
        except BaseException as error:
            outcome = "cancelled" if isinstance(error, asyncio.CancelledError) else "failed"
            error_type = type(error).__name__
            raise
        finally:
            logger.info(
                "execution_container_phase_finished",
                **fields,
                duration_seconds=time.monotonic() - started,
                outcome=outcome,
                error_type=error_type,
            )

    async def run(
        self, program: str, timeout: int = 60, workdir: str | None = None
    ) -> ExecutionResult:
        if self.config.level != "L2":
            raise RuntimeError(
                f"docker.level={self.config.level} 无代码执行能力：run() 仅 L2"
                "（Docker 完整 userland）可用——L1 文件层的装置容器从不启动、"
                "exec 单元从不存在"
            )
        exec_name = f"tlon-agent-{self.agent_id}{EXEC_NAME_MARKER}{uuid.uuid4().hex[:8]}"
        container: Container | None = None
        creation: asyncio.Task[Container] | None = None
        starting: asyncio.Task[None] | None = None
        try:
            kwargs = self._container_kwargs(
                name=exec_name,
                command=["timeout", str(timeout), "bash", "-c", program],
                working_dir=workdir or self.config.working_dir,
            )
            if self.config.network_mode == "gitea":
                if self._gitea_access is None:
                    raise RuntimeError("Gitea member access is unavailable")
                if self._execution_image is None:
                    raise RuntimeError("Gitea development image has not been prepared")
                kwargs["image"] = self._execution_image
                access = await self._gitea_access(self.agent_id)
                kwargs["network_mode"] = access.network
                kwargs["environment"] = execution_environment(
                    access.url, access.username, access.token
                )
            with self._execution_phase("create", exec_name):
                creation = asyncio.create_task(
                    asyncio.to_thread(self.client.containers.create, **kwargs)
                )
                container = await asyncio.shield(creation)
            with self._execution_phase("start", exec_name):
                starting = asyncio.create_task(asyncio.to_thread(container.start))
                await asyncio.shield(starting)
            try:
                with self._execution_phase("wait", exec_name):
                    wait_result = await asyncio.wait_for(
                        asyncio.to_thread(container.wait), timeout=timeout + 5
                    )
            except TimeoutError:
                logger.warning("command_timeout", timeout=timeout, container_name=exec_name)
                return ExecutionResult(
                    exit_code=-1, stdout="", stderr=f"Command timed out after {timeout} seconds"
                )

            with self._execution_phase("logs_stdout", exec_name):
                stdout_bytes = await asyncio.to_thread(container.logs, stdout=True, stderr=False)
            with self._execution_phase("logs_stderr", exec_name):
                stderr_bytes = await asyncio.to_thread(container.logs, stdout=False, stderr=True)
            status_code = wait_result.get("StatusCode")
            exit_code: int = status_code if isinstance(status_code, int) else -1
            stdout = (
                stdout_bytes.decode("utf-8", errors="replace")
                if isinstance(stdout_bytes, bytes)
                else ""
            )
            stderr = (
                stderr_bytes.decode("utf-8", errors="replace")
                if isinstance(stderr_bytes, bytes)
                else ""
            )

            if exit_code == 124:
                logger.warning("command_timeout", timeout=timeout, container_name=exec_name)
                return ExecutionResult(
                    exit_code=-1,
                    stdout=stdout,
                    stderr=f"Command timed out after {timeout} seconds",
                )

            return ExecutionResult(exit_code=exit_code, stdout=stdout, stderr=stderr)

        except Exception as e:
            if self.config.network_mode == "gitea":
                logger.error("gitea_execution_error", agent_id=self.agent_id)
                return ExecutionResult(
                    exit_code=-1,
                    stdout="",
                    stderr="Gitea execution unavailable; check Gitea member status",
                )
            logger.error(
                "command_execution_error", error_type=type(e).__name__, container_name=exec_name
            )
            return ExecutionResult(exit_code=-1, stdout="", stderr=str(e))
        finally:

            async def cleanup() -> None:
                unit = container
                if unit is None and creation is not None:
                    try:
                        unit = await creation
                    except Exception:
                        return
                if starting is not None:
                    with suppress(Exception):
                        await starting
                if unit is not None:
                    try:
                        with self._execution_phase("cleanup", exec_name):
                            await asyncio.to_thread(unit.remove, force=True)
                    except Exception as error:
                        logger.warning(
                            "exec_container_remove_error",
                            container_name=exec_name,
                            error_type=type(error).__name__,
                        )

            finishing = asyncio.create_task(cleanup())
            interrupted = False
            while not finishing.done():
                try:
                    await asyncio.shield(finishing)
                except asyncio.CancelledError:
                    interrupted = True
            finishing.result()
            if interrupted:
                raise asyncio.CancelledError


    async def _cabinet_io_retry(self, path: str, call: Callable[[], _T]) -> _T:
        try:
            return await asyncio.to_thread(call)
        except APIError as e:
            if e.status_code not in (404, 409):
                raise
            logger.warning("cabinet_io_retry", path=path, error=str(e))
            await self.ensure_running()
            return await asyncio.to_thread(call)

    async def check_path(self, path: str, allowed_paths: list[str], *, write: bool = False) -> None:
        from tlon.sandbox.path_guard import resolve_container_path

        resolved = resolve_container_path(path, self.config.working_dir, allowed_paths)
        if write and is_author_path(resolved, self.config.working_dir):
            raise ValueError(f"{author_root(self.config.working_dir)} is read-only")
        if write and (resolved == "/tlon-home" or resolved.startswith("/tlon-home/")):
            raise ValueError("/tlon-home is read-only")
        if not self.container:
            await self.ensure_running()
        current = ""
        for part in resolved.strip("/").split("/"):
            current = posixpath.join(current or "/", part)
            try:
                metadata = await asyncio.to_thread(self._path_stat, current)
            except NotFound:
                if write:
                    return
                raise FileNotFoundError(f"Path not found: {current}") from None
            except APIError as exc:
                raise RuntimeError(f"Cannot validate sandbox path: {exc}") from exc
            if metadata is None:
                raise RuntimeError(f"Missing sandbox path metadata: {current}")
            mode = metadata.get("mode", 0)
            if metadata.get("linkTarget") or mode & (1 << 27) or stat_module.S_ISLNK(mode & 0xFFFF):
                raise ValueError(f"Symbolic links are not allowed in file paths: {current}")

    async def read_file(self, path: str) -> bytes:
        if not self.container:
            await self.ensure_running()

        if not self.container:
            raise RuntimeError("Container not available")

        logger.debug("file_read", path=path)

        tar_bytes = await self.fetch_archive(path)

        filename = path.rsplit("/", 1)[-1]
        with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:*") as tar:
            member = next(
                (m for m in tar.getmembers() if m.name.removeprefix("./") == filename),
                None,
            )
            if member is None or not member.isfile():
                raise RuntimeError(f"Path is a directory or not a regular file: {path}")
            extracted = tar.extractfile(member)
            if extracted is None:
                raise RuntimeError(f"Failed to extract {filename} from archive for {path}")
            return extracted.read()

    async def fetch_archive(self, path: str) -> bytes:
        if not self.container:
            await self.ensure_running()

        if not self.container:
            raise RuntimeError("Container not available")

        try:
            return await self._cabinet_io_retry(path, lambda: self._fetch_archive(path))
        except NotFound as e:
            raise FileNotFoundError(f"Path not found in container: {path}") from e
        except APIError as e:
            logger.error("archive_fetch_error", path=path, error=str(e))
            raise RuntimeError(f"get_archive failed for {path}: {e}") from e

    def _path_stat(self, path: str) -> dict[str, Any] | None:
        if self.container is None:
            raise RuntimeError("Container not available")
        stream, stat = self.container.get_archive(path)
        close = getattr(stream, "close", None)
        if close is not None:
            close()
        return stat

    def _fetch_archive(self, path: str) -> bytes:
        if self.container is None:
            raise RuntimeError("Container not available")
        stream, _stat = self.container.get_archive(path)
        buf = io.BytesIO()
        for chunk in stream:
            buf.write(chunk)
        return buf.getvalue()

    async def write_file(self, path: str, content: bytes) -> bool:
        if not self.container:
            await self.ensure_running()

        if not self.container:
            raise RuntimeError("Container not available")

        try:
            ok = await self._cabinet_io_retry(path, lambda: self._write_archive(path, content))
        except APIError as e:
            logger.error("file_write_error", path=path, error=str(e))
            raise RuntimeError(f"write_file failed for {path}: {e}") from e
        if not ok:
            logger.error("file_write_error", path=path)
            raise RuntimeError(f"write_file failed: put_archive returned False for {path}")

        logger.debug("file_written", path=path, size=len(content))
        return True

    def _write_archive(self, path: str, content: bytes) -> bool:
        if self.container is None:
            raise RuntimeError("Container not available")

        parent, _, filename = path.rpartition("/")
        anchor = parent or "/"
        missing: list[str] = []
        while anchor != "/":
            try:
                self._path_stat(anchor)
                break
            except NotFound:
                missing.append(anchor)
                anchor = anchor.rpartition("/")[0] or "/"

        tar_stream = io.BytesIO()
        with tarfile.open(fileobj=tar_stream, mode="w") as tar:
            for directory in reversed(missing):
                info = tarfile.TarInfo(name=directory.removeprefix(anchor).lstrip("/"))
                info.type = tarfile.DIRTYPE
                info.mode = 0o755
                tar.addfile(info)
            name = path.removeprefix(anchor).lstrip("/") if missing else filename
            info = tarfile.TarInfo(name=name)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))

        return bool(self.container.put_archive(anchor, tar_stream.getvalue()))

    async def file_exists(self, path: str) -> bool:
        if not self.container:
            await self.ensure_running()

        try:
            await self._cabinet_io_retry(path, lambda: self._path_stat(path))
        except NotFound:
            return False
        except APIError as e:
            logger.error("file_exists_error", path=path, error=str(e))
            raise RuntimeError(f"file_exists failed for {path}: {e}") from e
        return True
