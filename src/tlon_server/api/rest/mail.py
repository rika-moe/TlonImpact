import json
import sqlite3

from aiohttp import web

from tlon_foundation.logger import get_logger
from tlon_server.api.send_mail import SendMailError, parse_send_mail_fields
from tlon_server.application.mail import MailSubmissionError

from .common import RestHandlerBase, _parse_limit

logger = get_logger("tlon_server.api.rest")


class MailHandlers(RestHandlerBase):

    async def handle_inbox(self, request: web.Request) -> web.Response:
        if not self.mail:
            return self._json_response(
                {"status": "error", "message": "Mail storage not available"}, status=503
            )

        if "username" in request.query:
            return self._json_response(
                {"error": "Identity is managed by the server", "reason": "identity_managed"},
                status=400,
            )
        username = self.identity.require_username()

        limit = _parse_limit(request, default=50, maximum=200)
        if limit <= 0:
            return self._json_response(
                {"error": "limit must be positive", "reason": "invalid_limit"}, status=400
            )
        try:
            result = await self.mail.inbox_page(username, limit, request.query.get("before"))
        except ValueError as exc:
            return self._json_response({"error": str(exc), "reason": "invalid_cursor"}, status=400)
        return self._json_response(result)

    async def handle_member_mail(self, request: web.Request) -> web.Response:
        if not self.mail:
            return self._json_response(
                {"status": "error", "message": "Mail storage not available"}, status=503
            )

        member_id = request.match_info["member_id"].strip()
        if not member_id or "/" in member_id or "\\" in member_id:
            return self._json_response(
                {"error": f"Invalid member_id: {member_id!r}", "reason": "invalid_member_id"},
                status=400,
            )

        limit = _parse_limit(request, default=50, maximum=200)
        if limit <= 0:
            return self._json_response(
                {"error": "limit must be positive", "reason": "invalid_limit"}, status=400
            )
        try:
            result = await self.mail.member_inbox_page(
                member_id, limit, request.query.get("before")
            )
        except ValueError as exc:
            return self._json_response({"error": str(exc), "reason": "invalid_cursor"}, status=400)
        if result is None:
            return self._json_response(
                {"error": f"Member '{member_id}' not found", "reason": "member_not_found"},
                status=404,
            )

        return self._json_response(result)

    async def handle_inbox_read(self, request: web.Request) -> web.Response:
        if not self.mail:
            return self._json_response({"error": "Mail storage not available"}, status=503)
        try:
            body = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            return self._json_response(
                {"error": "Invalid JSON", "reason": "invalid_json"}, status=400
            )
        if not isinstance(body, dict):
            return self._json_response(
                {"error": "Request body must be a JSON object", "reason": "invalid_body"},
                status=400,
            )
        if "username" in body or "username" in request.query:
            return self._json_response(
                {"error": "Identity is managed by the server", "reason": "identity_managed"},
                status=400,
            )
        username = self.identity.require_username()
        if not isinstance(body.get("read"), bool):
            return self._json_response(
                {"error": "Field 'read' must be a boolean", "reason": "invalid_read"}, status=400
            )
        selectors = [key for key in ("mail_id", "thread_id") if key in body]
        if len(selectors) != 1:
            return self._json_response(
                {
                    "error": "Exactly one of mail_id and thread_id is required",
                    "reason": "invalid_selector",
                },
                status=400,
            )
        selector = selectors[0]
        value = body[selector]
        if not isinstance(value, str) or not value.strip():
            return self._json_response(
                {"error": f"Invalid {selector}", "reason": f"invalid_{selector}"}, status=400
            )
        mail_ids = await self.mail.set_read(
            username.strip(),
            body["read"],
            **{selector: value.strip()},
        )
        if not mail_ids:
            return self._json_response(
                {"error": "Incoming mail not found", "reason": "mail_not_found"}, status=404
            )
        return self._json_response({"mail_ids": mail_ids, "read": body["read"]})

    async def handle_send_message(self, request: web.Request) -> web.Response:
        if not self.mail:
            return self._json_response(
                {"status": "error", "message": "Messaging not available"}, status=503
            )

        try:
            body = await request.json()
        except json.JSONDecodeError:
            return self._json_response(
                {"error": "Invalid JSON", "reason": "invalid_json"}, status=400
            )
        if not isinstance(body, dict):
            return self._json_response(
                {"error": "Request body must be a JSON object", "reason": "invalid_json"},
                status=400,
            )

        if "username" in body or "username" in request.query:
            return self._json_response(
                {"error": "Identity is managed by the server", "reason": "identity_managed"},
                status=400,
            )
        username = self.identity.require_username()

        parsed = parse_send_mail_fields(body)
        if isinstance(parsed, SendMailError):
            return self._json_response(
                {"error": parsed.message, "reason": parsed.reason}, status=400
            )

        logger.info(
            "rest_message_received",
            username=username,
            content=parsed.content,
            to=parsed.to,
            cc=parsed.cc,
        )

        try:
            receipt = await self.mail.send(
                username,
                parsed.content,
                to=parsed.to,
                cc=parsed.cc,
                subject=parsed.subject,
                in_reply_to=parsed.in_reply_to,
                thread_id=parsed.thread_id,
                request_id=parsed.request_id,
            )
        except MailSubmissionError as e:
            return self._json_response(
                {"error": str(e), "reason": e.reason, "invalid_recipients": e.invalid_recipients},
                status=409 if e.reason == "idempotency_conflict" else 400,
            )
        except (OSError, sqlite3.Error):
            return self._json_response(
                {
                    "error": "Submission result unknown; retry with the same request_id",
                    "reason": "submission_unknown",
                    "request_id": parsed.request_id,
                },
                status=503,
            )

        return self._json_response(receipt, status=202)
