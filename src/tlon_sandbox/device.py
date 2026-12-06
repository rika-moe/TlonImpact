import time
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

import structlog
from opentelemetry import trace

from tlon_foundation.logger import get_logger
from tlon_foundation.tracing import trace_context

_COMMAND_AUDIT_LIMIT = 200


@dataclass
class ExecutionResult:

    exit_code: int
    stdout: str
    stderr: str


@runtime_checkable
class ExecutionDevice(Protocol):

    async def run(
        self, program: str, timeout: int = 60, workdir: str | None = None
    ) -> ExecutionResult:
        ...

    async def check_path(self, path: str, allowed_paths: list[str], *, write: bool = False) -> None:
        ...

    async def read_file(self, path: str) -> bytes:
        ...

    async def fetch_archive(self, path: str) -> bytes:
        ...

    async def write_file(self, path: str, content: bytes) -> bool:
        ...

    async def file_exists(self, path: str) -> bool:
        ...

    def close(self) -> None:
        ...


def _is_timed_out(result: ExecutionResult) -> bool:
    return result.exit_code == -1 and result.stderr.startswith("Command timed out")


class AuditedExecutionDevice:

    def __init__(
        self,
        inner: ExecutionDevice,
        agent_id: str,
        logger: structlog.stdlib.BoundLogger | None = None,
    ) -> None:
        self._inner = inner
        self._agent_id = agent_id
        self._logger = logger if logger is not None else get_logger(__name__)

    async def run(
        self, program: str, timeout: int = 60, workdir: str | None = None
    ) -> ExecutionResult:
        with trace_context.start_span(
            "device.exec",
            source="sandbox",
            attributes={
                "agent_id": self._agent_id,
                "workdir": workdir,
                "command": program[:_COMMAND_AUDIT_LIMIT],
            },
        ):
            start = time.perf_counter()
            result = await self._inner.run(program, timeout=timeout, workdir=workdir)
            duration_ms = int((time.perf_counter() - start) * 1000)
            timed_out = _is_timed_out(result)
            span = trace.get_current_span()
            span.set_attribute("exit_code", result.exit_code)
            span.set_attribute("timed_out", timed_out)
            span.set_attribute("duration_ms", duration_ms)
            self._logger.info(
                "device_exec",
                agent_id=self._agent_id,
                workdir=workdir,
                command=program[:_COMMAND_AUDIT_LIMIT],
                exit_code=result.exit_code,
                timed_out=timed_out,
                duration_ms=duration_ms,
            )
            return result

    async def check_path(self, path: str, allowed_paths: list[str], *, write: bool = False) -> None:
        await self._inner.check_path(path, allowed_paths, write=write)

    async def read_file(self, path: str) -> bytes:
        return await self._inner.read_file(path)

    async def fetch_archive(self, path: str) -> bytes:
        return await self._inner.fetch_archive(path)

    async def write_file(self, path: str, content: bytes) -> bool:
        return await self._inner.write_file(path, content)

    async def file_exists(self, path: str) -> bool:
        return await self._inner.file_exists(path)

    def close(self) -> None:
        self._inner.close()
