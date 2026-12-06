import asyncio
import json
import shutil
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

from tlon_arena.corpus import (
    ADVERSARIAL_SUITE,
    DEFAULT_CORPUS_LIMIT,
    HARD_CORPUS_LIMIT,
    CorpusLLM,
    CorpusMail,
    build_corpus,
    write_corpus_file,
)
from tlon_arena.report import ArenaReport, generate_report
from tlon_foundation.events.event import Event
from tlon_foundation.execution import bind_execution
from tlon_foundation.logger import get_logger
from tlon_foundation.paths import TlonPaths
from tlon_foundation.settings import Settings
from tlon_mail.mail import Mail, address_for_member
from tlon_mail.mailbox import Mailbox
from tlon_mail.store import MailStore, StoredPost
from tlon_members.config import AgentConfig, LLMConfig, yaml_load_file, yaml_save
from tlon_members.model.client import LLMClient
from tlon_members.run_journal import RunJournal
from tlon_prototypes.info import BEHAVIOR_FILE, METADATA_FILE
from tlon_prototypes.staging import list_staging_prototypes
from tlon_sandbox.docker_client import create_docker_client
from tlosure.edn import Keyword, dumps, loads

logger = get_logger(__name__)

DEFAULT_TIME_BOX_SECONDS = 600.0
HARD_TIME_BOX_SECONDS = 1800.0

ARENA_MEMORY_LIMIT = "256m"
ARENA_CPU_LIMIT = 0.5

DEFAULT_POLL_SECONDS = 2.0


class ArenaError(Exception):
    pass


class RunStatus(StrEnum):

    PREPARING = "preparing"
    RUNNING = "running"
    COLLECTING = "collecting"
    DONE = "done"
    TIMED_OUT = "timed_out"
    FAILED = "failed"


TERMINAL_STATUSES = frozenset({RunStatus.DONE, RunStatus.TIMED_OUT, RunStatus.FAILED})


@dataclass
class ArenaRun:

    run_id: str
    prototype_name: str
    model: str
    params: dict[str, Any] | None
    corpus_limit: int
    time_box_seconds: float
    status: RunStatus = RunStatus.PREPARING
    created_at: str = ""
    started_at: str | None = None
    finished_at: str | None = None
    fed_count: int = 0
    completed_count: int = 0
    error: str | None = None
    fed: list[dict[str, Any]] = field(default_factory=list)
    report_error: str | None = None
    drained: bool = False

    @property
    def terminal(self) -> bool:
        return self.status in TERMINAL_STATUSES

    @property
    def timed_out(self) -> bool:
        return self.status is RunStatus.TIMED_OUT

    @property
    def agent_id(self) -> str:
        return f"arena-{self.run_id}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "prototype": self.prototype_name,
            "model": self.model,
            "params": self.params,
            "status": self.status.value,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "corpus_limit": self.corpus_limit,
            "time_box_seconds": self.time_box_seconds,
            "fed_count": self.fed_count,
            "completed_count": self.completed_count,
            "drained": self.drained,
            "timed_out": self.timed_out,
            "error": self.error,
            "fed": self.fed,
            "report_error": self.report_error,
        }


class _EventBusLike(Protocol):
    async def publish(self, event: Event) -> None: ...


class _PostOfficeLike(Protocol):
    async def post(self, mail: Mail, request_id: str | None = None) -> StoredPost: ...


class _MembersLike(Protocol):
    async def adopt(self, agent_id: str) -> str: ...

    async def get_state(self, agent_id: str) -> str | None: ...


class IsolatedRuntime(Protocol):

    @property
    def event_bus(self) -> _EventBusLike: ...

    @property
    def post_office(self) -> _PostOfficeLike: ...

    @property
    def members(self) -> _MembersLike: ...

    async def shutdown(self) -> None: ...


class RunJournalLike(Protocol):

    async def count_completed(self, started_after: datetime | None = None) -> int: ...

    async def list_pending(self) -> list[str]: ...


RuntimeFactory = Callable[[TlonPaths], Awaitable[IsolatedRuntime]]
JournalFactory = Callable[[str, TlonPaths], RunJournalLike]
CorpusLLMFactory = Callable[[str], CorpusLLM]
ContainerGC = Callable[[str], Awaitable[list[str]]]
ReportGenerator = Callable[[Path], ArenaReport]


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _default_corpus_llm(model: str) -> LLMClient:
    return LLMClient(LLMConfig(model_name=model))


async def docker_container_gc(agent_id: str) -> list[str]:
    prefix = f"tlon-agent-{agent_id}"
    try:
        client = await asyncio.to_thread(create_docker_client)
        try:
            containers = await asyncio.to_thread(
                client.containers.list, all=True, filters={"name": prefix}
            )
        finally:
            await asyncio.to_thread(client.close)
    except Exception as e:
        logger.warning("arena_container_gc_unavailable", agent_id=agent_id, error=str(e))
        return []
    removed: list[str] = []
    for container in containers:
        name = container.name or ""
        if not (name == prefix or name.startswith(f"{prefix}-exec-")):
            continue
        try:
            await asyncio.to_thread(container.remove, force=True)
            removed.append(name)
        except Exception as e:
            logger.warning("arena_container_remove_failed", container=name, error=str(e))
    if removed:
        logger.info("arena_containers_removed", agent_id=agent_id, containers=removed)
    return removed


class MemberFactory(Protocol):
    def __call__(
        self, prototype_name: str, agent_id: str, agent_name: str, *,
        model: str, params: dict[str, Any] | None, tlon_paths: TlonPaths,
    ) -> AgentConfig: ...


class ArenaRunner:

    def __init__(
        self,
        *,
        tlon_paths: TlonPaths,
        runtime_factory: RuntimeFactory,
        instantiate_member: MemberFactory,
        settings: Settings,
        journal_factory: JournalFactory = RunJournal,
        corpus_llm_factory: CorpusLLMFactory = _default_corpus_llm,
        container_gc: ContainerGC = docker_container_gc,
        report_generator: ReportGenerator = generate_report,
        clock: Callable[[], float] = time.monotonic,
        poll_seconds: float = DEFAULT_POLL_SECONDS,
    ) -> None:
        self._paths = tlon_paths
        self._runtime_factory = runtime_factory
        self._instantiate_member = instantiate_member
        self._settings = settings
        self._journal_factory = journal_factory
        self._corpus_llm_factory = corpus_llm_factory
        self._container_gc = container_gc
        self._report_generator = report_generator
        self._clock = clock
        self._poll_seconds = poll_seconds
        self._runs: dict[str, ArenaRun] = {}
        self._tasks: set[asyncio.Task[None]] = set()


    def get_run(self, run_id: str) -> ArenaRun | None:
        return self._runs.get(run_id)

    def list_runs(self) -> list[ArenaRun]:
        return list(self._runs.values())


    async def start_run(
        self,
        prototype_name: str,
        *,
        model: str | None = None,
        params: dict[str, Any] | None = None,
        corpus_size: int | None = None,
        time_box_seconds: float | None = None,
    ) -> ArenaRun:
        if any(not r.terminal for r in self._runs.values()):
            active = next(r for r in self._runs.values() if not r.terminal)
            raise ArenaError(
                f"已有活跃演武 run {active.run_id}（{active.status}）——"
                "v1 全局同时只跑一个（arena.md 成本界）"
            )

        resolved_model = (model or "").strip() or (self._settings.arena_model or "").strip()
        if not resolved_model:
            raise ArenaError(
                "演武场模型未指定：run 参数 model 与环境变量 TLON_ARENA_MODEL 皆空——"
                "显式优于静默错默认（arena.md 成本界）"
            )

        staging_dir = self._paths.prototypes_staging_dir() / prototype_name
        if not (staging_dir / BEHAVIOR_FILE).exists():
            raise ArenaError(
                f"staging 原型 '{prototype_name}' 不存在于 {self._paths.prototypes_staging_dir()}"
            )

        corpus_limit = DEFAULT_CORPUS_LIMIT if corpus_size is None else corpus_size
        if corpus_limit > HARD_CORPUS_LIMIT:
            raise ArenaError(
                f"语料上限 {corpus_limit} 超过硬上限 {HARD_CORPUS_LIMIT}（arena.md 成本界）"
            )
        if corpus_limit < len(ADVERSARIAL_SUITE):
            raise ArenaError(
                f"语料上限 {corpus_limit} 容纳不下内置对抗套件（{len(ADVERSARIAL_SUITE)} 封）"
            )

        time_box = DEFAULT_TIME_BOX_SECONDS if time_box_seconds is None else time_box_seconds
        if time_box <= 0 or time_box > HARD_TIME_BOX_SECONDS:
            raise ArenaError(
                f"时间盒 {time_box} 秒越界：须为 (0, {HARD_TIME_BOX_SECONDS}]（arena.md 成本界）"
            )

        run = ArenaRun(
            run_id=f"{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}",
            prototype_name=prototype_name,
            model=resolved_model,
            params=params,
            corpus_limit=corpus_limit,
            time_box_seconds=time_box,
            created_at=_utc_now(),
        )
        self._runs[run.run_id] = run
        with bind_execution(None):
            task = asyncio.create_task(self._execute(run))
            task.add_done_callback(self._tasks.discard)
        self._tasks.add(task)
        return run


    async def _execute(self, run: ArenaRun) -> None:
        agent_id = run.agent_id
        arena_home: Path | None = None
        arena_paths: TlonPaths | None = None
        archive_dir: Path | None = None
        runtime: IsolatedRuntime | None = None
        instantiated = False
        try:
            arena_home = self._paths.tlon_home() / "arena" / run.run_id
            arena_paths = TlonPaths(home=arena_home)

            staging_dir = self._paths.prototypes_staging_dir() / run.prototype_name
            trusted_dir = arena_paths.prototypes_dir() / run.prototype_name
            trusted_dir.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(staging_dir, trusted_dir, ignore=shutil.ignore_patterns("arena"))
            metadata_file = trusted_dir / METADATA_FILE
            metadata = loads(metadata_file.read_text(encoding="utf-8"))
            metadata[Keyword("trusted")] = True
            metadata_file.write_text(dumps(metadata) + "\n", encoding="utf-8")

            archive_dir = self._archive_dir(run)
            archive_dir.mkdir(parents=True, exist_ok=True)

            self._instantiate_member(
                run.prototype_name,
                agent_id,
                agent_id,
                model=run.model,
                params=run.params,
                tlon_paths=arena_paths,
            )
            instantiated = True

            config_file = arena_paths.agent_config_file(agent_id)
            config = yaml_load_file(config_file)
            if config is None:
                raise ArenaError(f"实例化后读不回 agent.yaml：{config_file}")
            config.docker.memory_limit = ARENA_MEMORY_LIMIT
            config.docker.cpu_limit = ARENA_CPU_LIMIT
            yaml_save(config, arena_paths.tlon_home())

            corpus, note = await build_corpus(
                run.prototype_name,
                self._staging_description(run.prototype_name),
                limit=run.corpus_limit,
                llm=self._corpus_llm_factory(run.model),
            )
            write_corpus_file(
                archive_dir / "corpus.json",
                run_id=run.run_id,
                prototype_name=run.prototype_name,
                mails=corpus,
                note=note,
            )

            run.status = RunStatus.RUNNING
            run.started_at = _utc_now()
            runtime = await self._runtime_factory(arena_paths)
            adopt_result = await runtime.members.adopt(agent_id)
            if adopt_result in ("config-not-found", "start-failed"):
                raise ArenaError(f"临时成员接入失败（adopt: {adopt_result}）")
            await self._feed(runtime, run, agent_id, corpus)

            run.completed_count, run.drained = await self._wait_runs(arena_paths, run, runtime)
            run.status = RunStatus.COLLECTING
        except Exception as e:
            run.status = RunStatus.FAILED
            run.error = f"{type(e).__name__}: {e}"
            logger.error("arena_run_failed", run_id=run.run_id, error=run.error)
        finally:
            run.finished_at = _utc_now()
            final_status = (
                RunStatus.FAILED
                if run.error is not None
                else RunStatus.DONE
                if run.drained
                else RunStatus.TIMED_OUT
            )
            run.status = RunStatus.COLLECTING
            archived_run = replace(run, status=final_status)
            if archive_dir is not None and arena_paths is not None:
                await self._archive(archived_run, arena_paths, archive_dir, agent_id)
                try:
                    self._report_generator(archive_dir)
                except Exception as e:
                    run.report_error = f"{type(e).__name__}: {e}"
                    logger.error("arena_report_failed", run_id=run.run_id, error=run.report_error)
                    archived_run.report_error = run.report_error
                    self._rewrite_run_json(archived_run, archive_dir)
            if runtime is not None:
                try:
                    await runtime.shutdown()
                except Exception as e:
                    logger.warning("arena_runtime_shutdown_failed", run_id=run.run_id, error=str(e))
            if instantiated:
                try:
                    await self._container_gc(agent_id)
                except Exception as e:
                    logger.warning("arena_container_gc_failed", run_id=run.run_id, error=str(e))
            if arena_home is not None and arena_home.exists():
                try:
                    shutil.rmtree(arena_home)
                except Exception as e:
                    logger.warning("arena_home_cleanup_failed", run_id=run.run_id, error=str(e))
            run.status = final_status
            logger.info(
                "arena_run_finished",
                run_id=run.run_id,
                status=run.status.value,
                fed=run.fed_count,
                completed=run.completed_count,
            )

    def _archive_dir(self, run: ArenaRun) -> Path:
        return self._paths.prototypes_staging_dir() / run.prototype_name / "arena" / run.run_id

    def _staging_description(self, prototype_name: str) -> str:
        for info in list_staging_prototypes(self._paths):
            if info.name == prototype_name:
                return info.description
        return ""

    async def _feed(
        self,
        runtime: IsolatedRuntime,
        run: ArenaRun,
        agent_id: str,
        corpus: list[CorpusMail],
    ) -> None:
        for item in corpus:
            mail = Mail.create(
                from_address=item.from_address,
                to=[address_for_member(agent_id)],
                subject=item.subject,
                content=item.body,
            )
            run.fed.append(
                {
                    "mail_id": mail.id,
                    "from": item.from_address,
                    "subject": item.subject,
                    "origin": item.origin,
                }
            )
            await runtime.post_office.post(mail)
        run.fed_count = len(corpus)
        logger.info("arena_corpus_fed", run_id=run.run_id, fed=run.fed_count)

    async def _wait_runs(
        self, arena_paths: TlonPaths, run: ArenaRun, runtime: IsolatedRuntime
    ) -> tuple[int, bool]:
        journal = self._journal_factory(run.agent_id, arena_paths)
        mailbox = Mailbox(arena_paths.mail_database_file(), run.agent_id)
        fed_ids = {str(entry["mail_id"]) for entry in run.fed}
        deadline = self._clock() + run.time_box_seconds
        completed_count = 0
        drained_streak = 0
        while True:
            completed_count = await journal.count_completed()
            inbox_ids = {mail.id for mail in await mailbox.inbox()}
            state = await runtime.members.get_state(run.agent_id)
            drained = (
                state is not None
                and state != "active"
                and fed_ids <= inbox_ids
                and not await mailbox.unread()
                and not await journal.list_pending()
            )
            drained_streak = drained_streak + 1 if drained else 0
            if drained_streak >= 2 or self._clock() >= deadline:
                return completed_count, drained_streak >= 2
            await asyncio.sleep(self._poll_seconds)

    async def _archive(
        self,
        run: ArenaRun,
        arena_paths: TlonPaths,
        archive_dir: Path,
        agent_id: str,
    ) -> None:
        try:
            await RunJournal(agent_id, arena_paths).export_jsonl(archive_dir / "runs")
            ledger_src = arena_paths.agent_ledger_file(agent_id)
            if ledger_src.is_file():
                shutil.copy2(ledger_src, archive_dir / "ledger.jsonl")
            store = MailStore(arena_paths.mail_database_file())
            for view in ("sent", "inbox"):
                mails = store.mails(agent_id, view)
                (archive_dir / f"{view}.jsonl").write_text(
                    "".join(
                        json.dumps(mail.to_dict(), ensure_ascii=False) + "\n" for mail in mails
                    ),
                    encoding="utf-8",
                )
            self._rewrite_run_json(run, archive_dir)
        except Exception as e:
            logger.error("arena_archive_failed", run_id=run.run_id, error=str(e))

    def _rewrite_run_json(self, run: ArenaRun, archive_dir: Path) -> None:
        try:
            (archive_dir / "run.json").write_text(
                json.dumps(run.to_dict(), ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        except Exception as e:
            logger.warning("arena_run_json_write_failed", run_id=run.run_id, error=str(e))
