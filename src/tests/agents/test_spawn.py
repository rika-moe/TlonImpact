import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID

import pytest

from tlon_foundation.events.event_bus import EventBus
from tlon_foundation.paths import TlonPaths
from tlon_members.agent_registry import AgentRegistry
from tlon_members.config import AgentConfig, AgentInfoProvider, LLMConfig, yaml_load_file
from tlon_members.lifecycle_service.ports import SpawnRejectedError
from tlon_prototypes.ports import PrototypeError
from tlon_server.runtime.create_registry import create_registry
from tlon_server.runtime.prototype_admission import write_trusted_prototype

_FIXTURE_MODULES = {
    "{:version 2 :handlers {:mail-delivered work.fixture6bdb126e/handle0}}\n": {
        "work/fixture6bdb126e.tlon": '(ns work.fixture6bdb126e (:export handle0))\n(defn handle0 [event] (let [msg (get event :mail) self (get event :self)] (let [action0 (mail-forward {:mail_id (mail-field msg :id) :to ["sink@tlon.internal"]})] {:result nil})))\n'
    }
}


ECHO_EDN = "{:version 2 :handlers {:mail-delivered work.fixture6bdb126e/handle0}}\n"

_SPAWNER_MODEL = "test/spawner-model"


class _FakeProvider(AgentInfoProvider):

    def __init__(self, model: str | None = _SPAWNER_MODEL):
        self._model = model
        self.reloaded: list[str] = []

    def get_config(self, agent_id: str) -> AgentConfig | None:
        llm = LLMConfig(model_name=self._model) if self._model is not None else None
        return AgentConfig(id=agent_id, name=agent_id, llm=llm)

    def get_all_ids(self) -> set[str]:
        return set(self.reloaded)

    async def reload_agent(self, agent_id: str) -> bool:
        self.reloaded.append(agent_id)
        return True


def _registry(
    paths: TlonPaths, provider: _FakeProvider | None = None, *,
    max_activations: int = 8, max_depth: int = 3, quota: int = 2,
) -> AgentRegistry:
    registry = create_registry(
        EventBus(), provider or _FakeProvider(), paths, max_activations, max_depth, quota,
    )
    registry._start_agent = AsyncMock(return_value=None)
    registry.event_bus.publish = AsyncMock()
    return registry


def _write_prototype(p: TlonPaths, name: str) -> None:
    created = write_trusted_prototype(
        ECHO_EDN, modules=_FIXTURE_MODULES[ECHO_EDN], display_name="relay", tlon_paths=p
    )
    (p.prototypes_dir() / created.name).rename(p.prototypes_dir() / name)


class TestQuotaPersistence:
    @pytest.mark.parametrize("run_id", ["", "   "])
    async def test_spawn_requires_nonempty_run(self, tmp_path, run_id: str) -> None:
        p = TlonPaths(home=tmp_path)
        manager = _registry(p)
        with pytest.raises(SpawnRejectedError) as failure:
            await manager.spawn_member("worker", "甲", "boss-1", run_id)
        assert failure.value.reason == "invalid_run"
        assert not p.spawn_quota_ledger_file().exists()

    async def test_quota_survives_restart(self, tmp_path):
        p = TlonPaths(home=tmp_path)
        _write_prototype(p, "worker")
        manager = _registry(p)
        await manager.spawn_member("worker", "甲", "boss-1", "run-1")
        await manager.spawn_member("worker", "乙", "boss-1", "run-1")
        with pytest.raises(SpawnRejectedError) as exc:
            await manager.spawn_member("worker", "丙", "boss-1", "run-1")
        assert exc.value.reason == "run_quota"
        assert p.spawn_quota_ledger_file().exists()

        restarted = _registry(p)
        with pytest.raises(SpawnRejectedError) as exc:
            await restarted.spawn_member("worker", "丙", "boss-1", "run-1")
        assert exc.value.reason == "run_quota"
        await restarted.spawn_member("worker", "丁", "boss-1", "run-2")

    async def test_quota_counts_accumulate_across_restart(self, tmp_path):
        p = TlonPaths(home=tmp_path)
        _write_prototype(p, "worker")
        manager = _registry(p)
        await manager.spawn_member("worker", "甲", "boss-1", "run-1")

        restarted = _registry(p)
        await restarted.spawn_member("worker", "乙", "boss-1", "run-1")
        with pytest.raises(SpawnRejectedError) as exc:
            await restarted.spawn_member("worker", "丙", "boss-1", "run-1")
        assert exc.value.reason == "run_quota"

    async def test_old_session_ledger_is_not_run_quota(self, tmp_path):
        p = TlonPaths(home=tmp_path)
        _write_prototype(p, "worker")
        ledger = p.spawn_quota_ledger_file()
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_text(
            json.dumps(
                {"version": 1, "quota": [{"spawner": "boss-1", "session": "run-1", "count": 99}]}
            ),
            encoding="utf-8",
        )
        manager = _registry(p)
        await manager.spawn_member("worker", "甲", "boss-1", "run-1")
        entries = json.loads(ledger.read_text(encoding="utf-8"))["quota"]
        assert entries == [{"spawner": "boss-1", "run": "run-1", "count": 1}]

    async def test_corrupt_ledger_starts_empty(self, tmp_path):
        p = TlonPaths(home=tmp_path)
        _write_prototype(p, "worker")
        ledger = p.spawn_quota_ledger_file()
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_text("not json {{{", encoding="utf-8")

        manager = _registry(p)
        await manager.spawn_member("worker", "甲", "boss-1", "run-1")
        json.loads(p.spawn_quota_ledger_file().read_text(encoding="utf-8"))

    async def test_malformed_ledger_shape_starts_empty(self, tmp_path):
        p = TlonPaths(home=tmp_path)
        _write_prototype(p, "worker")
        ledger = p.spawn_quota_ledger_file()
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_text('{"quota": {"not": "a list"}}', encoding="utf-8")

        manager = _registry(p)
        await manager.spawn_member("worker", "甲", "boss-1", "run-1")

    async def test_malformed_entries_skipped_valid_kept(self, tmp_path):
        p = TlonPaths(home=tmp_path)
        _write_prototype(p, "worker")
        ledger = p.spawn_quota_ledger_file()
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_text(
            json.dumps(
                {
                    "version": 1,
                    "quota": [
                        {"spawner": "boss-1", "run": "run-1", "count": 2},
                        {"spawner": 1, "run": None, "count": "x"},
                    ],
                }
            ),
            encoding="utf-8",
        )

        manager = _registry(p)
        with pytest.raises(SpawnRejectedError) as exc:
            await manager.spawn_member("worker", "丙", "boss-1", "run-1")
        assert exc.value.reason == "run_quota"
        await manager.spawn_member("worker", "甲", "boss-2", "run-1")


class TestResourceLimits:
    @pytest.mark.parametrize("spawned_by", [None, "creator"])
    async def test_origin_without_endorsements_uses_fixed_quota(
        self, tmp_path: Path, spawned_by: str | None
    ) -> None:
        p = TlonPaths(home=tmp_path)
        _write_prototype(p, "worker")

        class Provider(_FakeProvider):
            def get_config(self, agent_id: str) -> AgentConfig:
                return AgentConfig(
                    id=agent_id,
                    name=agent_id,
                    spawned_by=spawned_by,
                    spawn_depth=1 if spawned_by else 0,
                    llm=LLMConfig(model_name=_SPAWNER_MODEL),
                )

        manager = _registry(p, Provider())
        for name in ["first", "second"]:
            child = await manager.spawn_member("worker", name, "boss-1", "run-1")
            assert child.spawned_by == "boss-1"
            assert child.spawn_depth == (2 if spawned_by else 1)
        with pytest.raises(SpawnRejectedError) as failure:
            await manager.spawn_member("worker", "third", "boss-1", "run-1")
        assert failure.value.reason == "run_quota"

    async def test_untrusted_prototype_rejected(self, tmp_path: Path) -> None:
        p = TlonPaths(home=tmp_path)
        _write_prototype(p, "worker")
        metadata = p.prototypes_dir() / "worker" / "prototype.tlon"
        metadata.write_text(
            metadata.read_text(encoding="utf-8").replace(":trusted true", ":trusted false"),
            encoding="utf-8",
        )
        manager = _registry(p)
        with pytest.raises(SpawnRejectedError) as failure:
            await manager.spawn_member("worker", "child", "boss-1", "run-1")
        assert failure.value.reason == "untrusted_prototype"
        assert not p.spawn_quota_ledger_file().exists()

    async def test_global_activation_limit(self, tmp_path: Path) -> None:
        p = TlonPaths(home=tmp_path)
        _write_prototype(p, "worker")
        manager = _registry(p, max_activations=1)
        manager._agents["active"] = MagicMock()
        with pytest.raises(SpawnRejectedError) as failure:
            await manager.spawn_member("worker", "child", "boss-1", "run-1")
        assert failure.value.reason == "max_activations"
        assert not p.spawn_quota_ledger_file().exists()

    async def test_depth_limit(self, tmp_path: Path) -> None:
        p = TlonPaths(home=tmp_path)
        _write_prototype(p, "worker")
        manager = _registry(p, max_depth=0)
        with pytest.raises(SpawnRejectedError) as failure:
            await manager.spawn_member("worker", "child", "boss-1", "run-1")
        assert failure.value.reason == "max_spawn_depth"
        assert not p.spawn_quota_ledger_file().exists()


class TestModelInheritance:

    async def test_child_inherits_spawner_model(self, tmp_path):
        p = TlonPaths(home=tmp_path)
        _write_prototype(p, "worker")
        manager = _registry(p)

        config = await manager.spawn_member("worker", "甲", "boss-1", "run-1")

        assert config.id.startswith("m-")
        assert UUID(hex=config.id[2:]).version == 4
        assert "worker" not in config.id
        assert config.llm is not None
        assert config.llm.model_name == _SPAWNER_MODEL
        on_disk = yaml_load_file(p.agent_config_file(config.id))
        assert on_disk is not None and on_disk.llm is not None
        assert config.docker.network_mode == "gitea"
        assert on_disk.docker.network_mode == "gitea"
        assert on_disk.llm.model_name == _SPAWNER_MODEL

    async def test_spawner_without_model_fails(self, tmp_path):
        p = TlonPaths(home=tmp_path)
        _write_prototype(p, "worker")
        manager = _registry(p, _FakeProvider(model=None))

        with pytest.raises(PrototypeError, match="model"):
            await manager.spawn_member("worker", "甲", "boss-1", "run-1")


class TestAdoptAgent:

    async def test_known_agent_config_reloaded_not_restarted(self, tmp_path):
        p = TlonPaths(home=tmp_path)
        provider = _FakeProvider()
        registry = _registry(p, provider)
        registry.register("m-1")
        registry._profiles["m-1"] = object()

        result = await registry.adopt_agent("m-1")

        assert result == "already-known"
        assert provider.reloaded == ["m-1"]
        assert "m-1" not in registry._profiles


async def test_spawn_reloads_before_charging_and_reports_failed_start(tmp_path: Path) -> None:
    paths = TlonPaths(home=tmp_path)
    _write_prototype(paths, "worker")
    provider = _FakeProvider()
    provider.reload_agent = AsyncMock(side_effect=[False, True])
    registry = _registry(paths, provider, quota=1)

    with pytest.raises(SpawnRejectedError) as rejected:
        await registry.spawn_member("worker", "first", "boss", "run")
    assert rejected.value.reason == "config_reload_failed"
    assert not paths.spawn_quota_ledger_file().exists()
    registry.event_bus.publish.assert_not_awaited()

    child = await registry.spawn_member("worker", "second", "boss", "run")
    assert child.id in registry._registered_ids
    event = registry.event_bus.publish.await_args.args[0]
    assert event.payload["agent_id"] == child.id
    assert event.payload["started"] is False


async def test_concurrent_spawns_share_last_run_slot(tmp_path: Path) -> None:
    paths = TlonPaths(home=tmp_path)
    _write_prototype(paths, "worker")
    entered = asyncio.Event()
    release = asyncio.Event()

    class BlockingProvider(_FakeProvider):
        async def reload_agent(self, agent_id: str) -> bool:
            entered.set()
            await release.wait()
            return await super().reload_agent(agent_id)

    provider = BlockingProvider()
    registry = _registry(paths, provider, quota=1)
    first = asyncio.create_task(registry.spawn_member("worker", "one", "boss", "run"))
    await asyncio.wait_for(entered.wait(), timeout=2)
    second = asyncio.create_task(registry.spawn_member("worker", "two", "boss", "run"))
    await asyncio.sleep(0)
    release.set()
    child = await first
    with pytest.raises(SpawnRejectedError) as failure:
        await second
    assert failure.value.reason == "run_quota"
    assert provider.reloaded == [child.id]
    assert json.loads(paths.spawn_quota_ledger_file().read_text())["quota"] == [
        {"spawner": "boss", "run": "run", "count": 1}
    ]
