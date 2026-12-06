import asyncio
import re
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

import aiohttp

from tlon.organization.mail.gateways import ExternalGatewayRegistry
from tlon.organization.mail.mail import HUMAN_ID_PREFIX, Mail, address_for_member
from tlon.organization.mail.post_office import PostOffice
from tlon_foundation.device import Device
from tlon_foundation.events.event import Event, EventType
from tlon_foundation.logger import get_logger
from tlon_foundation.paths import TlonPaths

if TYPE_CHECKING:
    from tlon.base.config import AgentInfoProvider
    from tlon_foundation.events.event_bus import EventBus

logger = get_logger(__name__)

GITHUB_FROM_ADDRESS = "notifications@github.com"

GATEWAY_MEMBER_ID = "gateway:github"

_FAILURE_CONCLUSIONS = frozenset({"failure", "timed_out"})

_BODY_EXCERPT_CHARS = 1000

_ANCHOR_RE = re.compile(r"\[([\w.-]+/[\w.-]+)#(\d+)\]")

_GITHUB_API = "https://api.github.com"

_HTTP_TIMEOUT = aiohttp.ClientTimeout(total=30)

HttpPost = Callable[[str, dict[str, str], dict[str, Any]], Awaitable[int]]


async def _aiohttp_post(url: str, headers: dict[str, str], body: dict[str, Any]) -> int:
    async with (
        aiohttp.ClientSession(timeout=_HTTP_TIMEOUT) as session,
        session.post(url, headers=headers, json=body) as response,
    ):
        return response.status


def _str(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _excerpt(body: Any) -> str:
    text = _str(body).strip()
    if len(text) > _BODY_EXCERPT_CHARS:
        return text[:_BODY_EXCERPT_CHARS] + "…"
    return text


class GitHubAdapter(Device):

    def __init__(
        self,
        event_bus: "EventBus",
        agent_info_provider: "AgentInfoProvider",
        gateway_registry: ExternalGatewayRegistry,
        tlon_paths: TlonPaths,
        post_office: PostOffice,
        recipient_id: str | None = None,
        github_token: str | None = None,
        http_post: HttpPost | None = None,
    ):
        super().__init__(event_bus=event_bus, name="GitHubAdapter")
        self._agent_info = agent_info_provider
        self._registry = gateway_registry
        self._paths = tlon_paths
        self._post_office = post_office
        self._recipient_id = recipient_id
        self._github_token = github_token
        self._http_post: HttpPost = http_post or _aiohttp_post
        self._threads: dict[str, tuple[str, int]] = {}

    async def initialize(self) -> None:
        self._registry.claim(GITHUB_FROM_ADDRESS, GATEWAY_MEMBER_ID)
        self.subscribe(EventType.MAIL_DELIVERED, self._on_mail_delivered)
        logger.info("github_adapter_initialized", egress_enabled=bool(self._github_token))

    async def shutdown(self) -> None:
        self.unsubscribe_all()

    async def receive(self, event_type: str, payload: dict[str, Any]) -> Mail | None:
        mapped = self._map_event(event_type, payload)
        if mapped is None:
            return None
        subject, content = mapped

        to = await asyncio.to_thread(self._recipient_addresses)
        if not to:
            logger.warning("github_event_skipped", reason="no_recipient", event_type=event_type)
            return None

        mail = Mail.create(
            from_address=GITHUB_FROM_ADDRESS,
            to=to,
            subject=subject,
            content=content,
        )
        receipt = await self._post_office.post(mail)
        mail = receipt.mail
        anchor = self._parse_anchor(mail.subject)
        if anchor is not None:
            self._threads[mail.id] = anchor
        logger.info("github_mail_published", event_type=event_type, mail_id=mail.id, to=mail.to)
        return mail


    async def _on_mail_delivered(self, event: Event) -> None:
        payload = event.payload
        if not isinstance(payload, dict) or payload.get("recipient") != GATEWAY_MEMBER_ID:
            return
        mail = payload.get("mail")
        if not isinstance(mail, Mail):
            logger.warning("github_egress_bad_payload", payload_type=type(mail).__name__)
            return
        if not self._github_token:
            logger.warning("github_egress_skipped", reason="no_token", mail_id=mail.id)
            return
        if not any(self._registry.owner_of(a) == GATEWAY_MEMBER_ID for a in [*mail.to, *mail.cc]):
            logger.warning("github_egress_skipped", reason="no_claimed_recipient", mail_id=mail.id)
            return
        target = self._thread_target(mail)
        if target is None:
            logger.error("github_egress_unmapped", mail_id=mail.id, subject=mail.subject)
            return
        repo, number = target
        url = f"{_GITHUB_API}/repos/{repo}/issues/{number}/comments"
        headers = {
            "Authorization": f"Bearer {self._github_token}",
            "Accept": "application/vnd.github+json",
        }
        try:
            status = await self._http_post(url, headers, {"body": mail.content})
        except Exception as e:
            logger.error(
                "github_egress_failed", mail_id=mail.id, repo=repo, number=number, error=str(e)
            )
            return
        if not 200 <= status < 300:
            logger.error(
                "github_egress_failed", mail_id=mail.id, repo=repo, number=number, status=status
            )
            return
        logger.info("github_egress_sent", mail_id=mail.id, repo=repo, number=number)

    def _thread_target(self, mail: Mail) -> tuple[str, int] | None:
        if mail.in_reply_to:
            hit = self._threads.get(mail.in_reply_to)
            if hit is not None:
                return hit
        return self._parse_anchor(mail.subject)

    @staticmethod
    def _parse_anchor(subject: str | None) -> tuple[str, int] | None:
        if not subject:
            return None
        match = _ANCHOR_RE.search(subject)
        if match is None:
            return None
        return match.group(1), int(match.group(2))


    def _map_event(self, event_type: str, payload: dict[str, Any]) -> tuple[str, str] | None:
        repository = payload.get("repository")
        repo = _str(repository.get("full_name")) if isinstance(repository, dict) else ""
        if not repo:
            logger.debug("github_event_skipped", reason="no_repository", event_type=event_type)
            return None

        action = _str(payload.get("action"))
        if event_type == "issues":
            return self._map_issues(repo, action, payload)
        if event_type == "issue_comment":
            return self._map_issue_comment(repo, action, payload)
        if event_type == "pull_request_review":
            return self._map_pull_request_review(repo, action, payload)
        if event_type == "check_run":
            return self._map_check_run(repo, action, payload)

        logger.debug("github_event_skipped", reason="unsupported_event", event_type=event_type)
        return None

    def _map_issues(
        self, repo: str, action: str, payload: dict[str, Any]
    ) -> tuple[str, str] | None:
        if action not in ("opened", "assigned"):
            logger.debug(
                "github_event_skipped",
                reason="unsupported_action",
                event_type="issues",
                action=action,
            )
            return None
        issue = payload.get("issue")
        if not isinstance(issue, dict):
            return self._bad_payload("issues", "issue")
        number = issue.get("number")
        title = _str(issue.get("title"))
        if not isinstance(number, int) or not title:
            return self._bad_payload("issues", "issue.number/title")
        author = _str(self._user_login(issue))
        assignee_obj = payload.get("assignee")
        assignee = _str(assignee_obj.get("login") if isinstance(assignee_obj, dict) else None)
        url = _str(issue.get("html_url"))
        if action == "opened":
            summary = f"新 issue: {title}"
        else:
            summary = f"issue 指派给 {assignee or '?'}: {title}"
        content = self._content(
            f"GitHub issue 事件（{action}）。",
            [
                ("仓库", repo),
                ("标题", title),
                ("作者", author),
                ("指派给", assignee),
                ("链接", url),
            ],
            issue.get("body"),
        )
        return f"[{repo}#{number}] {summary}", content

    def _map_issue_comment(
        self, repo: str, action: str, payload: dict[str, Any]
    ) -> tuple[str, str] | None:
        if action != "created":
            logger.debug(
                "github_event_skipped",
                reason="unsupported_action",
                event_type="issue_comment",
                action=action,
            )
            return None
        issue = payload.get("issue")
        comment = payload.get("comment")
        if not isinstance(issue, dict) or not isinstance(comment, dict):
            return self._bad_payload("issue_comment", "issue/comment")
        number = issue.get("number")
        if not isinstance(number, int):
            return self._bad_payload("issue_comment", "issue.number")
        kind = "PR" if isinstance(issue.get("pull_request"), dict) else "issue"
        author = _str(self._user_login(comment))
        url = _str(comment.get("html_url"))
        title = _str(issue.get("title"))
        content = self._content(
            f"GitHub {kind} 新评论。",
            [("仓库", repo), (f"{kind} 标题", title), ("评论者", author), ("链接", url)],
            comment.get("body"),
        )
        return f"[{repo}#{number}] {kind} 新评论 ({author})", content

    def _map_pull_request_review(
        self, repo: str, action: str, payload: dict[str, Any]
    ) -> tuple[str, str] | None:
        if action != "submitted":
            logger.debug(
                "github_event_skipped",
                reason="unsupported_action",
                event_type="pull_request_review",
                action=action,
            )
            return None
        pr = payload.get("pull_request")
        review = payload.get("review")
        if not isinstance(pr, dict) or not isinstance(review, dict):
            return self._bad_payload("pull_request_review", "pull_request/review")
        number = pr.get("number")
        if not isinstance(number, int):
            return self._bad_payload("pull_request_review", "pull_request.number")
        state = _str(review.get("state"))
        author = _str(self._user_login(review))
        url = _str(review.get("html_url"))
        title = _str(pr.get("title"))
        content = self._content(
            "GitHub PR review 提交。",
            [
                ("仓库", repo),
                ("PR 标题", title),
                ("review 状态", state),
                ("reviewer", author),
                ("链接", url),
            ],
            review.get("body"),
        )
        return f"[{repo}#{number}] PR review {state or 'submitted'} ({author})", content

    def _map_check_run(
        self, repo: str, action: str, payload: dict[str, Any]
    ) -> tuple[str, str] | None:
        check_run = payload.get("check_run")
        if not isinstance(check_run, dict):
            return self._bad_payload("check_run", "check_run")
        conclusion = _str(check_run.get("conclusion"))
        if action != "completed" or conclusion not in _FAILURE_CONCLUSIONS:
            logger.debug(
                "github_event_skipped",
                reason="not_a_failure",
                event_type="check_run",
                action=action,
                conclusion=conclusion,
            )
            return None
        name = _str(check_run.get("name"))
        url = _str(check_run.get("html_url"))
        branch = _str(self._head_branch(check_run))
        output = check_run.get("output")
        summary = output.get("summary") if isinstance(output, dict) else None
        content = self._content(
            "GitHub CI check 失败。",
            [
                ("仓库", repo),
                ("check", name),
                ("结论", conclusion),
                ("分支", branch),
                ("链接", url),
            ],
            summary,
        )
        return f"[{repo}] CI 失败: {name or '?'} ({conclusion})", content


    def _recipient_addresses(self) -> list[str]:
        if self._recipient_id:
            if self._member_exists(self._recipient_id):
                return [address_for_member(self._recipient_id)]
            logger.warning("github_recipient_not_found", recipient=self._recipient_id)
            return []
        return [
            address_for_member(human_id) for human_id in self._post_office.store.known_human_ids()
        ]

    def _member_exists(self, member_id: str) -> bool:
        if member_id.startswith(HUMAN_ID_PREFIX):
            return member_id in self._post_office.store.known_human_ids()
        return member_id in self._agent_info.get_all_ids()

    @staticmethod
    def _user_login(obj: Any) -> Any:
        if not isinstance(obj, dict):
            return None
        user = obj.get("user")
        return user.get("login") if isinstance(user, dict) else None

    @staticmethod
    def _head_branch(check_run: dict[str, Any]) -> Any:
        pull_requests = check_run.get("pull_requests")
        if isinstance(pull_requests, list) and pull_requests:
            first = pull_requests[0]
            head = first.get("head") if isinstance(first, dict) else None
            if isinstance(head, dict):
                return head.get("ref")
        return check_run.get("head_branch")

    @staticmethod
    def _bad_payload(event_type: str, field: str) -> tuple[str, str] | None:
        logger.warning(
            "github_event_skipped", reason="bad_payload", event_type=event_type, field=field
        )
        return None

    @staticmethod
    def _content(lead: str, fields: list[tuple[str, str]], body: Any) -> str:
        lines = [lead, "这是 GitHub webhook 的外部来信。", ""]
        lines.extend(f"{label}: {value}" for label, value in fields if value)
        excerpt = _excerpt(body)
        if excerpt:
            lines.extend(["", "---", excerpt])
        return "\n".join(lines)
