import asyncio
import copy
import json
import os
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import litellm
from litellm.exceptions import (
    APIConnectionError,
    APIError,
    BadRequestError,
    RateLimitError,
    Timeout,
)
from litellm.exceptions import (
    ContextWindowExceededError as _LitellmContextWindowExceeded,
)
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

from tlon_foundation.execution import (
    ModelRequestRejectedError,
    current_execution,
)
from tlon_foundation.logger import get_logger
from tlon_foundation.paths import TlonPaths
from tlon_foundation.tracing.trace_context import start_span
from tlon_members.config import LLMConfig
from tlon_members.ledger import LedgerWriter
from tlon_members.model.limits import estimate_model_input, model_output_limit, resolve_model_limits

logger = get_logger(__name__)


class ContextWindowExceededError(ModelRequestRejectedError):

    def __init__(self, message: str) -> None:
        super().__init__(message, "ContextWindowExceededError")


_CONTEXT_LENGTH_MARKERS = (
    "context_length",
    "context length",
    "maximum context",
    "context window",
)


def _is_context_length_error(error: BadRequestError) -> bool:
    if isinstance(error, _LitellmContextWindowExceeded):
        return True
    code = getattr(error, "code", None)
    text = f"{code or ''} {error}".lower()
    return any(marker in text for marker in _CONTEXT_LENGTH_MARKERS)


def _cache_token_counts(usage: dict[str, Any]) -> tuple[int, int]:
    details = usage.get("prompt_tokens_details") or {}
    return int(details.get("cached_tokens") or 0), int(details.get("cache_write_tokens") or 0)


def usage_total_tokens(usage: dict[str, int] | None) -> int:
    if usage is None:
        return 0
    total = usage.get("total_tokens")
    if isinstance(total, int) and not isinstance(total, bool):
        return total
    prompt = usage.get("prompt_tokens") or 0
    completion = usage.get("completion_tokens") or 0
    return prompt + completion


_EXPLICIT_CACHE_PROVIDERS = ("anthropic", "bedrock", "vertex_ai")


def _apply_cache_breakpoints(
    model: str, all_messages: list[dict[str, Any]], cache_prefix_len: int | None
) -> list[dict[str, Any]]:
    if model.split("/", 1)[0] not in _EXPLICIT_CACHE_PROVIDERS:
        return all_messages
    indexes = [0]
    if cache_prefix_len is not None and 0 < cache_prefix_len < len(all_messages):
        indexes.append(cache_prefix_len)
    marked = list(all_messages)
    for i in indexes:
        message = marked[i]
        content = message.get("content")
        if not isinstance(content, str):
            continue
        marked[i] = {
            **message,
            "content": [{"type": "text", "text": content, "cache_control": {"type": "ephemeral"}}],
        }
    return marked


@dataclass
class ToolCall:

    id: str
    function_name: str
    arguments: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": "function",
            "function": {
                "name": self.function_name,
                "arguments": json.dumps(self.arguments),
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ToolCall":
        function = data.get("function") or {}
        try:
            arguments = json.loads(function.get("arguments") or "{}")
        except json.JSONDecodeError:
            arguments = {}
        return cls(
            id=data["id"],
            function_name=function.get("name", ""),
            arguments=arguments if isinstance(arguments, dict) else {},
        )


def validate_tool_call_ids(calls: list[ToolCall]) -> None:
    seen: set[str] = set()
    for call in calls:
        if call.id in seen:
            raise ValueError(f"Duplicate ToolCall.id in one round: {call.id}")
        seen.add(call.id)


@dataclass
class LLMResponse:

    content: str | None
    tool_calls: list[ToolCall] | None = None
    finish_reason: str = "stop"
    usage: dict[str, int] | None = None
    reasoning_content: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "content": self.content,
            "tool_calls": ([tc.to_dict() for tc in self.tool_calls] if self.tool_calls else None),
            "finish_reason": self.finish_reason,
            "usage": self.usage,
            "reasoning_content": self.reasoning_content,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LLMResponse":
        raw_calls = data.get("tool_calls")
        return cls(
            content=data.get("content"),
            tool_calls=[ToolCall.from_dict(tc) for tc in raw_calls] if raw_calls else None,
            finish_reason=data.get("finish_reason", "stop"),
            usage=data.get("usage"),
            reasoning_content=data.get("reasoning_content"),
        )


class LLMClient:

    def __init__(
        self,
        config: LLMConfig,
        agent_id: str | None = None,
        tlon_paths: TlonPaths | None = None,
    ):
        self.config = config
        self.max_retries = config.max_retries
        self.base_delay = config.base_delay
        self._ledger: LedgerWriter | None = None
        if agent_id is not None:
            if tlon_paths is None:
                raise ValueError("tlon_paths is required when agent_id is set")
            self._ledger = LedgerWriter(tlon_paths.agent_ledger_file(agent_id))

    def configuration_snapshot(self) -> dict[str, Any]:
        config = resolve_model_limits(self.config)
        return {name: getattr(config, name) for name in LLMConfig.model_fields}

    async def chat(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        timeout: float | None = None,
        purpose: str | None = None,
        run_id: str | None = None,
        cache_prefix_len: int | None = None,
        max_tokens: int | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> LLMResponse:
        scope = current_execution()
        if scope is None:
            client = copy.copy(self)
            client.config = resolve_model_limits(self.config)
            tokens = estimate_model_input(
                client.config.model_name or "",
                [{"role": "system", "content": system_prompt}, *messages],
                tools,
            )
            output = model_output_limit(client.config, tokens, max_tokens)
            if output <= 0:
                raise ContextWindowExceededError("No output space remains in model context window")
            return await client._chat_accounted(
                system_prompt,
                messages,
                tools,
                timeout,
                purpose,
                run_id,
                cache_prefix_len,
                output,
                **({"response_format": response_format} if response_format is not None else {}),
            )
        run_id = scope.root_id
        frozen = await asyncio.to_thread(scope.store.load_model_context, scope.root_id, "config")
        if frozen is None:
            frozen = await asyncio.to_thread(
                scope.store.freeze_model_context,
                scope.root_id,
                "config",
                self.configuration_snapshot(),
            )
        client = copy.copy(self)
        client.config = LLMConfig.model_validate(frozen)
        client.max_retries = client.config.max_retries
        client.base_delay = client.config.base_delay
        history = await asyncio.to_thread(
            scope.store.lookup_model_path, scope.root_id, scope.next_model_path()
        )
        if history is not None:
            requested = json.loads(history["request_json"])["output_limit"]
            estimated_input = 0
        else:
            estimated_input = estimate_model_input(
                client.config.model_name or "",
                [{"role": "system", "content": system_prompt}, *messages],
                tools,
            )
            requested = model_output_limit(client.config, estimated_input, max_tokens)
            if requested <= 0:
                await scope.initialize()
                budget = await asyncio.to_thread(scope.store.budget_usage, scope.root_id)
                model_output_limit(
                    client.config,
                    estimated_input,
                    max_tokens,
                    remaining=budget["remaining"],
                    measure=scope.measure,
                )
                raise ContextWindowExceededError("No output space remains in model context window")
        request = {
            "model": client.config.model_name,
            "api_base": client.config.api_base,
            "messages": [{"role": "system", "content": system_prompt}, *messages],
            "tools": tools,
            "timeout": timeout if timeout is not None else client.config.request_timeout,
            "purpose": purpose,
            "cache_prefix_len": cache_prefix_len,
            "max_tokens": max_tokens,
            "max_output_tokens": client.config.max_output_tokens,
            "response_format": response_format,
        }

        async def execute(allowance: int) -> dict[str, Any]:
            response = await client._chat_accounted(
                system_prompt,
                messages,
                tools,
                timeout,
                purpose,
                run_id,
                cache_prefix_len,
                allowance,
                **({"response_format": response_format} if response_format is not None else {}),
            )
            return response.to_dict()

        try:
            response = await scope.model_call(
                request, requested, execute, estimated_input=estimated_input
            )
        except ModelRequestRejectedError as error:
            if error.error_type == "ContextWindowExceededError":
                raise ContextWindowExceededError(str(error)) from error
            raise
        return LLMResponse.from_dict(response)

    async def _chat_accounted(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        timeout: float | None = None,
        purpose: str | None = None,
        run_id: str | None = None,
        cache_prefix_len: int | None = None,
        max_tokens: int | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> LLMResponse:
        all_messages = [{"role": "system", "content": system_prompt}] + messages

        logger.info(
            "llm_request",
            model=self.config.model_name,
            message_count=len(all_messages),
            messages=all_messages,
        )

        with start_span(
            "llm.request",
            source="llm_client",
            attributes={
                "llm.model": self.config.model_name,
                "llm.message_count": len(all_messages),
            },
        ):
            span = trace.get_current_span()
            start_time = time.time()
            start_cpu = time.process_time()
            try:
                response = await self._chat_with_retries(
                    all_messages,
                    tools,
                    timeout,
                    cache_prefix_len,
                    max_tokens,
                    **({"response_format": response_format} if response_format is not None else {}),
                )
            except Exception as e:
                span.set_status(Status(StatusCode.ERROR, str(e)))
                span.record_exception(e)
                raise

            duration_ms = int((time.time() - start_time) * 1000)
            cpu_ms = int((time.process_time() - start_cpu) * 1000)

            if response.usage:
                prompt_tokens = response.usage.get("prompt_tokens")
                completion_tokens = response.usage.get("completion_tokens")
                cached_tokens, cache_write_tokens = _cache_token_counts(response.usage)
                if prompt_tokens is not None:
                    span.set_attribute("llm.usage.prompt_tokens", prompt_tokens)
                if completion_tokens is not None:
                    span.set_attribute("llm.usage.completion_tokens", completion_tokens)
                span.set_attribute("llm.usage.cached_tokens", cached_tokens)
                span.set_attribute("llm.usage.cache_write_tokens", cache_write_tokens)
                try:
                    await self._record_usage(
                        response,
                        purpose=purpose,
                        run_id=run_id,
                        duration_ms=duration_ms,
                        cpu_ms=cpu_ms,
                    )
                except Exception as error:
                    logger.warning("ledger_append_failed", error=str(error))

            logger.info(
                "llm_response",
                model=self.config.model_name,
                usage=response.usage,
                response=response.content,
                tool_calls=[
                    {"name": tc.function_name, "arguments": tc.arguments}
                    for tc in response.tool_calls
                ]
                if response.tool_calls
                else None,
            )
            return response

    async def _record_usage(
        self,
        response: LLMResponse,
        *,
        purpose: str | None,
        run_id: str | None,
        duration_ms: int,
        cpu_ms: int,
    ) -> None:
        if self._ledger is None or not response.usage:
            return
        cached_tokens, cache_write_tokens = _cache_token_counts(response.usage)
        record = {
            "ts": datetime.now(UTC).isoformat(),
            "event": "llm_call",
            "model": self.config.model_name,
            "prompt_tokens": response.usage.get("prompt_tokens", 0),
            "completion_tokens": response.usage.get("completion_tokens", 0),
            "cached_tokens": cached_tokens,
            "cache_write_tokens": cache_write_tokens,
            "duration_ms": duration_ms,
            "cpu_ms": cpu_ms,
            "purpose": purpose,
            "run_id": run_id,
        }
        try:
            await self._ledger.append(record)
        except Exception as e:
            logger.warning("ledger_append_failed", error=str(e))

    async def _chat_with_retries(
        self,
        all_messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        timeout: float | None,
        cache_prefix_len: int | None,
        max_tokens: int | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> LLMResponse:
        model_name = self.config.model_name
        if model_name is None or "/" not in model_name:
            raise ValueError(
                f"LLM model '{model_name}' is not in provider/model form: "
                "在成员 agent.yaml 的 llm.model_name 配置 provider/model 形式的模型"
                "（如 deepseek/deepseek-chat）"
            )
        provider = model_name.split("/", 1)[0]
        key_env = f"{provider.upper().replace('-', '_')}_API_KEY"
        if not os.getenv(key_env):
            raise ValueError(
                f"LLM API key 未配置：provider '{provider}' 需要环境变量 "
                f"{key_env}（写入 ~/.tlon/.env 或进程环境）"
            )

        if max_tokens is not None and (type(max_tokens) is not int or max_tokens <= 0):
            raise ValueError("max_tokens must be a positive integer")

        params: dict[str, Any] = {
            "model": model_name,
            "messages": _apply_cache_breakpoints(model_name, all_messages, cache_prefix_len),
            "timeout": timeout if timeout is not None else self.config.request_timeout,
            "api_base": self.config.api_base or None,
            "num_retries": 0,
            "max_tokens": max_tokens,
        }

        if response_format is not None:
            params["response_format"] = response_format
        if tools:
            params["tools"] = tools
            params["tool_choice"] = "auto"

        last_error: Exception | None = None

        for attempt in range(self.max_retries):
            scope = current_execution()
            if scope is not None:
                scope.check()
                remaining = scope.remaining_seconds()
                if remaining is not None:
                    params["timeout"] = min(params["timeout"], remaining)
            try:
                response = await litellm.acompletion(**params)
                return self._parse_response(response)

            except RateLimitError as e:
                if current_execution() is not None:
                    raise ModelRequestRejectedError(str(e), type(e).__name__) from e
                last_error = e
                logger.warning(
                    "llm_retry",
                    reason="rate_limit",
                    attempt=attempt + 1,
                    max_retries=self.max_retries,
                )

            except Timeout as e:
                if current_execution() is not None:
                    raise
                last_error = e
                logger.warning(
                    "llm_retry",
                    reason="timeout",
                    attempt=attempt + 1,
                    max_retries=self.max_retries,
                )

            except APIConnectionError as e:
                if current_execution() is not None:
                    raise
                last_error = e
                logger.warning(
                    "llm_retry",
                    reason="connection_error",
                    attempt=attempt + 1,
                    max_retries=self.max_retries,
                    error=str(e),
                )

            except BadRequestError as e:
                if _is_context_length_error(e):
                    logger.error("llm_context_window_exceeded", error=str(e))
                    raise ContextWindowExceededError(str(e)) from e
                logger.error("llm_error", error=str(e))
                if current_execution() is not None:
                    raise ModelRequestRejectedError(str(e), type(e).__name__) from e
                raise

            except APIError as e:
                if current_execution() is not None:
                    raise
                last_error = e
                logger.warning(
                    "llm_retry",
                    reason="api_error",
                    attempt=attempt + 1,
                    max_retries=self.max_retries,
                    error=str(e),
                )

            except Exception as e:
                logger.error("llm_error", error=str(e), exc_info=True)
                raise

            if attempt < self.max_retries - 1:
                delay = self.base_delay * (2**attempt)
                logger.info("llm_retry_wait", delay_seconds=delay)
                await asyncio.sleep(delay)

        logger.error("llm_error", error=str(last_error), max_retries=self.max_retries)
        raise last_error or Exception("LLM call failed after all retries")

    def _parse_response(self, response: Any) -> LLMResponse:
        choice = response.choices[0]
        message = choice.message

        tool_calls: list[ToolCall] | None = None
        if message.tool_calls:
            tool_calls = []
            for tc in message.tool_calls:
                try:
                    args = json.loads(tc.function.arguments)
                except json.JSONDecodeError:
                    logger.warning(
                        "tool_arguments_parse_failed",
                        tool_call_id=tc.id,
                        tool_name=tc.function.name,
                        arguments=tc.function.arguments,
                    )
                    args = {}

                tool_calls.append(
                    ToolCall(
                        id=tc.id,
                        function_name=tc.function.name,
                        arguments=args,
                    )
                )

        reasoning_content = getattr(message, "reasoning_content", None)

        return LLMResponse(
            content=message.content,
            tool_calls=tool_calls,
            finish_reason=choice.finish_reason,
            usage=response.usage.model_dump() if response.usage else None,
            reasoning_content=reasoning_content,
        )
