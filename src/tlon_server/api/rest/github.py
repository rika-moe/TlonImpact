import hashlib
import hmac
import json

from aiohttp import web

from tlon_foundation.logger import get_logger

from .common import RestHandlerBase

logger = get_logger("tlon_server.api.rest")


class GitHubWebhookMixin(RestHandlerBase):

    async def handle_github_webhook(self, request: web.Request) -> web.Response:
        secret = self.github_webhook_secret
        if not secret or not self.github_ingress or self.events is None:
            return self._json_response(
                {"status": "error", "message": "GitHub webhook not configured"},
                status=503,
            )

        body = await request.read()

        signature = request.headers.get("X-Hub-Signature-256", "")
        expected = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            logger.warning("github_webhook_rejected", reason="bad_signature")
            return self._json_response(
                {"error": "Invalid signature", "reason": "bad_signature"}, status=401
            )

        event_type = request.headers.get("X-GitHub-Event", "")
        if not event_type:
            return self._json_response(
                {"error": "Missing X-GitHub-Event header", "reason": "missing_event"},
                status=400,
            )

        try:
            payload = json.loads(body)
        except json.JSONDecodeError:
            return self._json_response(
                {"error": "Invalid JSON", "reason": "invalid_json"}, status=400
            )
        if not isinstance(payload, dict):
            return self._json_response(
                {"error": "Request body must be a JSON object", "reason": "invalid_json"},
                status=400,
            )

        logger.info("github_webhook_received", event_type=event_type)
        mail_id = await self.events.receive_github_event(event_type, payload)
        if mail_id is None:
            return self._json_response({"status": "ignored"})
        return self._json_response({"status": "accepted", "mail_id": mail_id}, status=202)
