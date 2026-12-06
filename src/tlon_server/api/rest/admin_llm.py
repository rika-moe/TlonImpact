from typing import Any

import litellm
from aiohttp import web

from tlon_server.application.model_setup import SetupError

from .common import RestHandlerBase

_MODELS_PER_MILLION = 1_000_000


def _chat_models() -> list[dict[str, Any]]:
    models: list[dict[str, Any]] = []
    for key, info in litellm.model_cost.items():
        if "/" not in key or info.get("mode") != "chat":
            continue
        input_cost = info.get("input_cost_per_token")
        output_cost = info.get("output_cost_per_token")
        cache_read_cost = info.get("cache_read_input_token_cost")
        models.append(
            {
                "model": key,
                "provider": info.get("litellm_provider") or key.split("/", 1)[0],
                "context_window": info.get("max_input_tokens"),
                "input_price": (
                    input_cost * _MODELS_PER_MILLION if input_cost is not None else None
                ),
                "output_price": (
                    output_cost * _MODELS_PER_MILLION if output_cost is not None else None
                ),
                "cache_read_price": (
                    cache_read_cost * _MODELS_PER_MILLION if cache_read_cost is not None else None
                ),
                "supports_prompt_caching": bool(info.get("supports_prompt_caching")),
                "supports_function_calling": bool(info.get("supports_function_calling")),
                "deprecation_date": info.get("deprecation_date"),
            }
        )
    models.sort(key=lambda m: (m["provider"], m["model"]))
    return models


class AdminLlmHandlers(RestHandlerBase):

    async def handle_list_llm_models(self, request: web.Request) -> web.Response:
        models = _chat_models()
        return self._json_response({"status": "success", "models": models, "count": len(models)})

    async def handle_model_setup_status(self, request: web.Request) -> web.Response:
        return self._json_response(
            self.model_setup.status() if self.model_setup else {"enabled": False}
        )

    async def handle_model_setup(self, request: web.Request) -> web.Response:
        if self.model_setup is None:
            return self._json_response({"error": "此入口未提供模型配置服务。"}, status=404)
        if self.identity.username is None:
            return self._json_response({"error": "请先设置实例名字。"}, status=409)
        try:
            body = await request.json()
        except (ValueError, TypeError):
            return self._json_response({"error": "配置格式无效。"}, status=400)
        try:
            return self._json_response(await self.model_setup.configure(body))
        except SetupError as exc:
            return self._json_response({"error": str(exc)}, status=400)
