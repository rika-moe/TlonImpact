import json
from typing import Any

from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

from tlon_foundation.logger import get_logger
from tlon_foundation.tracing.trace_context import start_span
from tlon_operations.adapters import OperationTool
from tlon_operations.core import CallContext
from tlon_operations.tool_result import ToolResult

logger = get_logger(__name__)


class ToolExecutor:

    def __init__(self) -> None:
        self._tools: dict[str, OperationTool] = {}

    def register_tool(self, tool: OperationTool) -> None:
        if tool.name in self._tools:
            logger.warning("tool_overwritten", tool_name=tool.name)

        self._tools[tool.name] = tool
        logger.debug("tool_registered", tool_name=tool.name)

    def get_tool(self, tool_name: str) -> OperationTool:
        if tool_name not in self._tools:
            raise ValueError(f"Tool not found: {tool_name}")
        return self._tools[tool_name]

    def get_tool_definitions(self) -> list[dict[str, Any]]:
        return [tool.to_openai_definition() for tool in self._tools.values()]

    def list_tools(self) -> list[str]:
        return list(self._tools.keys())

    def has_tool(self, tool_name: str) -> bool:
        return tool_name in self._tools

    async def execute(
        self, tool_name: str, arguments: dict[str, Any], context: CallContext | None = None
    ) -> ToolResult:
        try:
            args_summary = json.dumps(arguments, ensure_ascii=False, default=str)[:200]
        except (TypeError, ValueError, RecursionError):
            args_summary = "<unserializable arguments>"
        log_arguments: Any = (
            args_summary if args_summary == "<unserializable arguments>" else arguments
        )
        with start_span(
            f"tool.{tool_name}",
            source="tool_executor",
            attributes={"tool.name": tool_name, "tool.arguments": args_summary},
        ):
            logger.info("tool_call", tool_name=tool_name, arguments=log_arguments)
            span = trace.get_current_span()
            try:
                result = await self._execute_inner(tool_name, arguments, context)
            except Exception as error:
                span.set_attribute("tool.success", False)
                span.set_attribute("tool.error", str(error))
                span.set_status(Status(StatusCode.ERROR, str(error)))
                logger.error("tool_blocked", tool_name=tool_name, error=str(error))
                raise
            span.set_attribute("tool.success", result.success)
            if not result.success:
                span.set_attribute("tool.error", result.error)
                span.set_status(Status(StatusCode.ERROR, result.error))
            logger.info(
                "tool_result",
                tool_name=tool_name,
                success=result.success,
                result=result.to_dict(),
            )
            return result

    async def _execute_inner(
        self, tool_name: str, arguments: dict[str, Any], context: CallContext | None = None
    ) -> ToolResult:
        tool = self._tools.get(tool_name)
        if not tool:
            logger.error("tool_not_found", tool_name=tool_name)
            return ToolResult(success=False, data={}, error=f"Tool not found: {tool_name}")

        return await tool.execute_context(arguments, context)
