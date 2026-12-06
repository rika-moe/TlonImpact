import asyncio
from pathlib import Path

import pytest

from tests.mail_helpers import make_office
from tests.program_helpers import write_program
from tlon_foundation.docker_config import DockerRuntimeConfig
from tlon_foundation.events.event import Event, EventType
from tlon_foundation.events.event_bus import EventBus
from tlon_foundation.paths import TlonPaths
from tlon_mail.mail import Mail
from tlon_mail.mailbox import Mailbox
from tlon_members.agent_registry import AgentRegistry
from tlon_members.config import AgentConfig, AgentInfoProvider, LLMConfig
from tlon_members.lifecycle import StartRequest
from tlon_members.lifecycle_service.ports import StopRejectedError
from tlon_members.loader import load_member_spec
from tlon_members.operations.registry_queries import RegistryQueries
from tlon_members.runtime import MemberRuntime
from tlon_server.runtime.create_registry import create_registry
from tlon_server.runtime.vocabulary import make_member_builtins

RELAY_EDN = "{:version 2 :handlers {:mail-delivered work/handle}}"
BOOTY_EDN = "{:version 2 :handlers {:mail-delivered work/handle :boot work/boot}}"
BOOT_ONLY_EDN = "{:version 2 :handlers {:boot work/boot}}"
MIXED_MEMBER_EDN = "{:version 2 :handlers {:mail-delivered work/optout :boot work/boot}}"
_MODULES = {
    "work.tlon": """(ns work (:export handle boot optout))
(defn boot [event] {:result nil})
(defn handle [event]
  (let [msg (get event :mail)]
    (mail-forward {:mail_id (mail-field msg :id) :to ["sink@tlon.internal"]}))
  {:result nil})
(defn optout [event]
  (let [msg (get event :mail)]
    (if (content-matches? msg "退订")
      (mail-send {:to [(mail-field msg :from)] :content "已为您处理退订" :in_reply_to (mail-field msg :id)}) nil))
  {:result nil})"""
}


class _StaticProvider(AgentInfoProvider):

    def __init__(self, configs: dict[str, AgentConfig]):
        self._configs = configs

    def get_config(self, agent_id: str) -> AgentConfig | None:
        return self._configs.get(agent_id)

    def get_all_ids(self) -> set[str]:
        return set(self._configs)


@pytest.fixture
async def bus():
    b = EventBus()
    await b.initialize()
    yield b
    await b.shutdown()


async def _wait_for(predicate, timeout: float = 3.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("timed out waiting for condition")


def _write_behavior(p: TlonPaths, agent_id: str, text: str) -> None:
    behavior = p.agent_behavior_file(agent_id)
    behavior.parent.mkdir(parents=True, exist_ok=True)
    write_program(behavior, text, _MODULES)


class TestRegistryStart:
    async def test_start_forwarding_member(self, bus, tmp_path, monkeypatch):
        p = TlonPaths(home=tmp_path)
        _write_behavior(p, "relay-1", RELAY_EDN)

        registry = create_registry(
            event_bus=bus,
            agent_info_provider=_StaticProvider(
                {
                    "relay-1": AgentConfig(
                        docker=DockerRuntimeConfig(network_mode="none"),
                        id="relay-1",
                        name="转发者",
                        llm=LLMConfig(
                            model_name="test/model", max_output_tokens=8192, context_window=128000
                        ),
                    )
                }
            ),
            tlon_paths=p,
            post_office=make_office(bus, tmp_path),
        )
        await registry.initialize()

        started: list[Event] = []
        bus.subscribe(EventType.AGENT_STARTED, lambda e: started.append(e))

        await bus.publish(
            Event(
                type=EventType.AGENT_START_REQUEST,
                payload=StartRequest(agent_id="relay-1", reason="boot"),
                source="adam",
            )
        )

        await _wait_for(lambda: registry.get_agent("relay-1") is not None)
        member = registry.get_agent("relay-1")
        assert member is not None
        assert member.get_state() == "waiting"

        await _wait_for(lambda: len(started) == 1)
        assert started[0].payload["agent_id"] == "relay-1"
        assert (
            started[0].payload["spec_hash"] == load_member_spec("relay-1", builtins=make_member_builtins(), tlon_paths=p).source_hash
        )

        await registry.shutdown()

    async def test_unknown_agent_refused(self, bus, tmp_path, monkeypatch):
        p = TlonPaths(home=tmp_path)
        registry = create_registry(
            event_bus=bus,
            agent_info_provider=_StaticProvider({}),
            tlon_paths=p,
            post_office=make_office(bus, tmp_path),
        )
        await registry.initialize()

        await bus.publish(
            Event(
                type=EventType.AGENT_START_REQUEST,
                payload=StartRequest(agent_id="nobody", reason="boot"),
                source="adam",
            )
        )
        await asyncio.sleep(0.2)
        assert registry.get_agent("nobody") is None

        await registry.shutdown()


class TestSpecDerivedLifecycle:

    async def _make_registry(self, bus, tmp_path, monkeypatch, configs, behaviors):
        p = TlonPaths(home=tmp_path)
        for agent_id, text in behaviors.items():
            _write_behavior(p, agent_id, text)
        registry = create_registry(
            event_bus=bus,
            agent_info_provider=_StaticProvider(configs),
            tlon_paths=p,
            post_office=make_office(bus, tmp_path),
        )
        await registry.initialize()
        for agent_id in configs:
            registry.register(agent_id)
        return registry

    async def test_boot_candidates_and_is_lazy(self, bus, tmp_path, monkeypatch):
        configs = {
            "booty-1": AgentConfig(
                docker=DockerRuntimeConfig(network_mode="none"), id="booty-1", name="常驻"
            ),
            "sleepy-1": AgentConfig(
                docker=DockerRuntimeConfig(network_mode="none"), id="sleepy-1", name="延迟"
            ),
        }
        registry = await self._make_registry(
            bus,
            tmp_path,
            monkeypatch,
            configs,
            {"booty-1": BOOTY_EDN, "sleepy-1": RELAY_EDN},
        )

        assert registry.boot_candidates() == ["booty-1"]
        assert registry.is_lazy("booty-1") is False
        assert registry.is_lazy("sleepy-1") is True

        await registry.shutdown()

    async def test_spawned_with_boot_rule_not_lazy(self, bus, tmp_path, monkeypatch):
        configs = {
            "c-relay-a1b2c3d4": AgentConfig(
                docker=DockerRuntimeConfig(network_mode="none"),
                id="c-relay-a1b2c3d4",
                name="外包",
                spawned_by="spawner-1",
            )
        }
        registry = await self._make_registry(
            bus, tmp_path, monkeypatch, configs, {"c-relay-a1b2c3d4": BOOTY_EDN}
        )

        assert "c-relay-a1b2c3d4" in registry.boot_candidates()
        assert registry.is_lazy("c-relay-a1b2c3d4") is False

        await registry.shutdown()

    async def test_unreadable_spec_is_lazy(self, bus, tmp_path, monkeypatch):
        configs = {
            "ghost-1": AgentConfig(
                docker=DockerRuntimeConfig(network_mode="none"), id="ghost-1", name="无规约"
            )
        }
        registry = await self._make_registry(bus, tmp_path, monkeypatch, configs, {})

        assert registry.boot_candidates() == []
        assert registry.is_lazy("ghost-1") is True

        await registry.shutdown()


class TestRegistryQueries:

    def test_non_string_input_reads_as_false(self, tmp_path):
        registry = create_registry(
            event_bus=EventBus(),
            agent_info_provider=_StaticProvider({}),
            tlon_paths=TlonPaths(home=tmp_path),
        )
        queries = RegistryQueries(registry)

        assert queries.is_sleeping(None) is False
        assert queries.is_running(None) is False
        assert queries.is_lazy(None) is False
        assert queries.is_lazy(42) is False
        assert registry.boot_candidates() == []

    def test_member_roster(self, tmp_path):
        from tlon_mail.post_office import PostOffice
        from tlon_mail.resolver import RecipientResolver
        from tlon_members.guardian_provider import GuardianAgentInfoProvider

        p = TlonPaths(home=tmp_path)
        configs = {
            "a-bai-1a2b3c4d": AgentConfig(
                docker=DockerRuntimeConfig(network_mode="none"),
                id="a-bai-1a2b3c4d",
                name="阿白",
                prototype="worker",
            ),
            "manual-1": AgentConfig(
                docker=DockerRuntimeConfig(network_mode="none"), id="manual-1", name="手册"
            ),
        }
        provider = _StaticProvider(configs)
        bus = EventBus()
        office = PostOffice(bus, RecipientResolver(GuardianAgentInfoProvider(provider), p), p)
        office.store.register_member("human:rika")
        office.store.retire("manual-1")
        registry = create_registry(
            event_bus=bus,
            agent_info_provider=provider,
            tlon_paths=p,
            post_office=office,
        )
        roster = RegistryQueries(registry).member_roster()

        assert roster.splitlines() == [
            "阿白（a-bai-1a2b3c4d） — a-bai-1a2b3c4d@tlon.internal",
            "Adam（adam） — adam@tlon.internal",
            "rika（rika） — rika@tlon.internal",
        ]
        assert set(registry.get_all_ids()) == set(configs)
        assert registry.get_config("rika") is None
        assert registry.get_config("adam") is None

    def test_empty_member_roster(self, tmp_path):
        from tlon_mail.post_office import PostOffice
        from tlon_mail.resolver import RecipientResolver

        paths = TlonPaths(home=tmp_path)
        provider = _StaticProvider({})
        bus = EventBus()
        office = PostOffice(bus, RecipientResolver(provider, paths), paths)
        registry = create_registry(
            event_bus=bus,
            agent_info_provider=provider,
            tlon_paths=paths,
            post_office=office,
        )
        assert RegistryQueries(registry).member_roster() == ""

    def test_member_roster_requires_post_office(self, tmp_path):
        registry = create_registry(
            event_bus=EventBus(),
            agent_info_provider=_StaticProvider({}),
            tlon_paths=TlonPaths(home=tmp_path),
        )
        with pytest.raises(RuntimeError, match="requires a post office"):
            RegistryQueries(registry).member_roster()


class TestWakeOnMail:

    async def _sleeping_registry(self, bus, tmp_path, monkeypatch, agent_id, text, running=False):
        p = TlonPaths(home=tmp_path)
        _write_behavior(p, agent_id, text)
        registry = create_registry(
            event_bus=bus,
            agent_info_provider=_StaticProvider(
                {
                    agent_id: AgentConfig(
                        docker=DockerRuntimeConfig(network_mode="none"),
                        id=agent_id,
                        name=agent_id,
                        llm=LLMConfig(
                            model_name="test/model", max_output_tokens=8192, context_window=128000
                        ),
                    )
                }
            ),
            tlon_paths=p,
            post_office=make_office(bus, tmp_path),
        )
        await registry.initialize()
        if running:
            await bus.publish(
                Event(
                    type=EventType.AGENT_START_REQUEST,
                    payload=StartRequest(agent_id=agent_id, reason="boot"),
                    source="adam",
                )
            )
            await _wait_for(lambda: registry.get_agent(agent_id) is not None)
        return registry

    async def _deliver(self, bus, recipient, trace: tuple | None = None):
        mail = Mail.create(
            from_address="alice@tlon.internal",
            content="wake up",
            to=[f"{recipient}@tlon.internal"],
        )
        kwargs = {
            "type": EventType.MAIL_DELIVERED,
            "payload": {"mail": mail, "recipient": recipient},
            "source": "mail_delivery",
        }
        if trace:
            kwargs["trace_id"], kwargs["span_id"], kwargs["parent_span_id"] = trace
        await bus.publish(Event(**kwargs))

    async def test_wake_sleeping_member(self, bus, tmp_path, monkeypatch):
        registry = await self._sleeping_registry(bus, tmp_path, monkeypatch, "worker-1", RELAY_EDN)
        starts: list[Event] = []
        bus.subscribe(EventType.AGENT_START_REQUEST, lambda e: starts.append(e))

        await self._deliver(bus, "worker-1")
        await _wait_for(lambda: len(starts) == 1)
        assert starts[0].payload.agent_id == "worker-1"
        assert starts[0].payload.reason == "wake"

        await _wait_for(lambda: registry.get_agent("worker-1") is not None)
        await registry.shutdown()

    async def test_wake_skips_running_member(self, bus, tmp_path, monkeypatch):
        registry = await self._sleeping_registry(
            bus, tmp_path, monkeypatch, "worker-1", RELAY_EDN, running=True
        )
        starts: list[Event] = []
        bus.subscribe(EventType.AGENT_START_REQUEST, lambda e: starts.append(e))

        await self._deliver(bus, "worker-1")
        await asyncio.sleep(0.2)
        assert len(starts) == 0

        await registry.shutdown()

    async def test_wake_skips_unsubscribed_spec(self, bus, tmp_path, monkeypatch):
        registry = await self._sleeping_registry(
            bus, tmp_path, monkeypatch, "quiet-1", BOOT_ONLY_EDN
        )
        starts: list[Event] = []
        bus.subscribe(EventType.AGENT_START_REQUEST, lambda e: starts.append(e))

        await self._deliver(bus, "quiet-1")
        await asyncio.sleep(0.2)
        assert len(starts) == 0

        await registry.shutdown()

    async def test_wake_joins_trace(self, bus, tmp_path, monkeypatch):
        registry = await self._sleeping_registry(bus, tmp_path, monkeypatch, "worker-1", RELAY_EDN)
        starts: list[Event] = []
        bus.subscribe(EventType.AGENT_START_REQUEST, lambda e: starts.append(e))

        await self._deliver(bus, "worker-1", trace=("abc", "def", "ghi"))
        await _wait_for(lambda: len(starts) == 1)
        assert starts[0].trace_id == "abc"
        assert starts[0].span_id == "def"
        assert starts[0].parent_span_id == "ghi"

        await _wait_for(lambda: registry.get_agent("worker-1") is not None)
        await registry.shutdown()

    async def test_wake_scan_executes_matching_optout_rule(self, bus, tmp_path, monkeypatch):
        p = TlonPaths(home=tmp_path)
        _write_behavior(p, "gu-yanxi-9", MIXED_MEMBER_EDN)
        registry = create_registry(
            event_bus=bus,
            agent_info_provider=_StaticProvider(
                {
                    "gu-yanxi-9": AgentConfig(
                        docker=DockerRuntimeConfig(network_mode="none"),
                        id="gu-yanxi-9",
                        name="客服",
                        llm=LLMConfig(
                            model_name="test/model", max_output_tokens=8192, context_window=128000
                        ),
                    )
                }
            ),
            tlon_paths=p,
            post_office=make_office(bus, tmp_path),
        )
        from tlon_mail.post_office import PostOffice
        from tlon_mail.resolver import RecipientResolver
        from tlon_mail.store import MailStore

        MailStore(p.mail_database_file()).register_member("human:user")
        registry._post_office = PostOffice(bus, RecipientResolver(registry, p), p)
        await registry.initialize()

        mailbox = Mailbox(p.mail_database_file(), "gu-yanxi-9")
        optout = Mail.create(
            from_address="user@tlon.internal",
            content="我要退订",
            to=["gu-yanxi-9@tlon.internal"],
        )
        await mailbox.append_inbox(optout)

        replies: list[Event] = []
        bus.subscribe(EventType.MAIL_NEW, lambda e: replies.append(e))

        await self._deliver(bus, "gu-yanxi-9")
        await _wait_for(lambda: registry.get_agent("gu-yanxi-9") is not None)
        await _wait_for(lambda: len(replies) == 1)
        assert replies[0].payload.content == "已为您处理退订"
        assert replies[0].payload.to == ["user@tlon.internal"]

        await registry.shutdown()


class TestMemberStopAndDrain:

    async def _make_registry(
        self, bus, tmp_path, monkeypatch, configs: dict[str, AgentConfig], homes=()
    ):
        p = TlonPaths(home=tmp_path)
        for agent_id in homes:
            (p.tlon_home() / agent_id).mkdir(parents=True, exist_ok=True)
        registry = create_registry(
            event_bus=bus,
            agent_info_provider=_StaticProvider(configs),
            tlon_paths=p,
            post_office=make_office(bus, tmp_path),
        )
        await registry.initialize()
        for agent_id in configs:
            registry.register(agent_id)
        return registry, p

    async def _start(self, bus, registry, agent_id: str) -> None:
        await bus.publish(
            Event(
                type=EventType.AGENT_START_REQUEST,
                payload=StartRequest(agent_id=agent_id, reason="boot"),
                source="adam",
            )
        )
        await _wait_for(lambda: registry.get_agent(agent_id) is not None)

    async def test_stop_member_sleeps_and_keeps_home(self, bus, tmp_path, monkeypatch):
        agent_id = "c-relay-a1b2c3d4"
        configs = {
            agent_id: AgentConfig(
                docker=DockerRuntimeConfig(network_mode="none"), id=agent_id, name="外包"
            )
        }
        registry, p = await self._make_registry(
            bus, tmp_path, monkeypatch, configs, homes=(agent_id,)
        )

        stopped: list[Event] = []
        bus.subscribe(EventType.AGENT_STOPPED, lambda e: stopped.append(e))

        assert await registry.stop_member(agent_id, stopped_by="test") is True

        assert registry.get_agent(agent_id) is None
        assert (p.tlon_home() / agent_id).exists()
        await _wait_for(lambda: len(stopped) == 1)
        assert stopped[0].payload["agent_id"] == agent_id
        assert stopped[0].payload["stopped_by"] == "test"
        assert "role" not in stopped[0].payload

        await registry.shutdown()

    async def test_stop_member_unknown_rejected(self, bus, tmp_path, monkeypatch):
        registry, _ = await self._make_registry(bus, tmp_path, monkeypatch, {})

        with pytest.raises(StopRejectedError) as exc:
            await registry.stop_member("nobody", stopped_by="test")
        assert exc.value.reason == "unknown_agent"

        await registry.shutdown()

    async def test_idle_drain_sleeps_and_keeps_home(self, bus, tmp_path, monkeypatch):
        agent_id = "c-relay-a1b2c3d4"
        configs = {
            agent_id: AgentConfig(
                docker=DockerRuntimeConfig(network_mode="none"),
                id=agent_id,
                name="外包",
                idle_timeout_seconds=0,
                llm=LLMConfig(
                    model_name="test/model", max_output_tokens=8192, context_window=128000
                ),
            )
        }
        registry, p = await self._make_registry(
            bus, tmp_path, monkeypatch, configs, homes=(agent_id,)
        )
        _write_behavior(p, agent_id, RELAY_EDN)
        await self._start(bus, registry, agent_id)

        sleeping: list[Event] = []
        bus.subscribe(EventType.AGENT_WAITING, lambda e: sleeping.append(e))

        await registry._drain_agent(agent_id, reason="drain")

        assert registry.get_agent(agent_id) is None
        assert (p.tlon_home() / agent_id).exists()
        await _wait_for(lambda: len(sleeping) == 1)

        await registry.shutdown()


class TestPendingStop:

    async def _running_member(self, bus, tmp_path, monkeypatch, agent_id="worker-1"):
        p = TlonPaths(home=tmp_path)
        _write_behavior(p, agent_id, RELAY_EDN)
        registry = create_registry(
            event_bus=bus,
            agent_info_provider=_StaticProvider(
                {
                    agent_id: AgentConfig(
                        docker=DockerRuntimeConfig(network_mode="none"),
                        id=agent_id,
                        name=agent_id,
                        llm=LLMConfig(
                            model_name="test/model", max_output_tokens=8192, context_window=128000
                        ),
                    )
                }
            ),
            tlon_paths=p,
            post_office=make_office(bus, tmp_path),
        )
        await registry.initialize()
        await bus.publish(
            Event(
                type=EventType.AGENT_START_REQUEST,
                payload=StartRequest(agent_id=agent_id, reason="boot"),
                source="adam",
            )
        )
        await _wait_for(lambda: registry.get_agent(agent_id) is not None)
        monkeypatch.setattr(AgentRegistry, "_PENDING_STOP_POLL_SECONDS", 0.05)
        work = {"count": 1}
        monkeypatch.setattr(
            MemberRuntime,
            "is_busy",
            property(lambda self: bool(work["count"])),
        )
        return registry, work

    async def test_when_idle_registers_pending_not_rejected(self, bus, tmp_path, monkeypatch):
        registry, _ = await self._running_member(bus, tmp_path, monkeypatch)

        assert await registry.stop_member("worker-1", stopped_by="test", when_idle=True) is False
        assert registry.get_agent("worker-1") is not None
        assert registry._pending_stops == {"worker-1": "test"}
        assert len(registry._pending_stop_tasks) == 1

        await registry.shutdown()

    async def test_when_idle_repeated_registration_is_idempotent(self, bus, tmp_path, monkeypatch):
        registry, _ = await self._running_member(bus, tmp_path, monkeypatch)

        assert await registry.stop_member("worker-1", stopped_by="first", when_idle=True) is False
        assert await registry.stop_member("worker-1", stopped_by="second", when_idle=True) is False
        assert registry._pending_stops == {"worker-1": "second"}
        assert len(registry._pending_stop_tasks) == 1

        await registry.shutdown()

    async def test_pending_stop_fires_when_work_drain(self, bus, tmp_path, monkeypatch):
        registry, work = await self._running_member(bus, tmp_path, monkeypatch)

        stopped: list[Event] = []
        bus.subscribe(EventType.AGENT_STOPPED, lambda e: stopped.append(e))

        assert await registry.stop_member("worker-1", stopped_by="test", when_idle=True) is False
        assert registry.get_agent("worker-1") is not None

        work["count"] = 0
        await _wait_for(lambda: registry.get_agent("worker-1") is None)
        assert registry._pending_stops == {}
        assert registry._pending_stop_tasks == {}
        await _wait_for(lambda: len(stopped) == 1)
        assert stopped[0].payload["agent_id"] == "worker-1"
        assert stopped[0].payload["stopped_by"] == "test"

        await registry.shutdown()

    async def test_pending_stop_fulfilled_by_immediate_stop(self, bus, tmp_path, monkeypatch):
        registry, work = await self._running_member(bus, tmp_path, monkeypatch)

        assert await registry.stop_member("worker-1", stopped_by="test", when_idle=True) is False
        work["count"] = 0
        assert await registry.stop_member("worker-1", stopped_by="test") is True

        assert registry._pending_stops == {}
        await _wait_for(lambda: registry._pending_stop_tasks == {})

        await registry.shutdown()

    async def test_when_idle_false_still_rejected(self, bus, tmp_path, monkeypatch):
        registry, _ = await self._running_member(bus, tmp_path, monkeypatch)

        for kwargs in ({}, {"when_idle": False}):
            with pytest.raises(StopRejectedError) as exc:
                await registry.stop_member("worker-1", stopped_by="test", **kwargs)
            assert exc.value.reason == "active_work"
        assert registry.get_agent("worker-1") is not None
        assert registry._pending_stops == {}

        await registry.shutdown()


async def test_registry_shutdown_stops_members_concurrently(tmp_path: Path) -> None:
    from types import SimpleNamespace

    registry = create_registry(
        event_bus=EventBus(),
        agent_info_provider=_StaticProvider({}),
        tlon_paths=TlonPaths(home=tmp_path),
    )
    all_started = asyncio.Event()
    started: list[str] = []
    count = 4
    for index in range(count):
        member_id = str(index)

        async def shutdown(member_id: str = member_id) -> None:
            started.append(member_id)
            if len(started) == count:
                all_started.set()
            await all_started.wait()

        registry._agents[member_id] = SimpleNamespace(shutdown=shutdown)
    await asyncio.wait_for(registry.shutdown(), 1)
    assert len(started) == count


async def test_lifecycle_task_outlives_request_scope(bus: EventBus, tmp_path: Path) -> None:
    from tlon_foundation.execution import ExecutionScope, bind_execution, current_execution
    from tlon_members.program_store import ProgramStore

    registry = create_registry(
        event_bus=bus,
        agent_info_provider=_StaticProvider({}),
        tlon_paths=TlonPaths(home=tmp_path),
        post_office=make_office(bus, tmp_path),
    )
    parent = ExecutionScope(ProgramStore(None), "request", 1, "output")
    observed: list[ExecutionScope | None] = []

    async def lifecycle() -> None:
        observed.append(current_execution())

    with bind_execution(parent):
        registry._launch_lifecycle(lifecycle())
        assert current_execution() is parent
    parent.cancel()
    await asyncio.gather(*registry._lifecycle_tasks)
    assert observed == [None]
