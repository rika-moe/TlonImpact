from abc import ABC, abstractmethod
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator

from tlon.base.component import Component
from tlon.base.device import Device
from tlon.base.events.event import EventType
from tlon.base.events.event_bus import EventBus
from tlon.base.logger import get_logger
from tlon.base.paths import TlonPaths

logger = get_logger(__name__)

DEFAULT_CONTEXT_WINDOW = 262144




class AgentInfoProvider(ABC):

    @abstractmethod
    def get_config(self, agent_id: str) -> "AgentConfig | None":
        pass

    @abstractmethod
    def get_all_ids(self) -> set[str]:
        pass


    async def reload_agent(self, agent_id: str) -> bool:
        return False

    def delete_agent(self, agent_id: str) -> None:
        raise NotImplementedError(f"{type(self).__name__} does not support delete_agent")




class LLMConfig(BaseModel):

    model_name: str | None = None
    max_output_tokens: int | None = Field(default=None, gt=0, exclude=True)
    top_p: float = 0.9
    context_window: int | None = None
    api_base: str | None = None
    max_retries: int = Field(default=3, exclude=True)
    base_delay: float = Field(default=1.0, exclude=True)
    request_timeout: float = Field(default=300.0, exclude=True)


class DockerRuntimeConfig(BaseModel):

    level: str = "L1"
    image: str = "ubuntu:22.04"
    working_dir: str = "/workspace"
    memory_limit: str = "512m"
    cpu_limit: float = 1.0
    network_mode: str = "gitea"

    @field_validator("level")
    @classmethod
    def validate_level(cls, v: str) -> str:
        if v not in ("L0", "L1", "L2"):
            raise ValueError(
                f'docker.level 只接受 "L0"（无执行装置）、"L1"（文件层）或 '
                f'"L2"（Docker 完整 userland），收到 {v!r}'
            )
        return v


class ToolConfig(BaseModel):

    per_timeout: float = 30.0
    allowed_paths: list[str] = Field(default_factory=lambda: ["/workspace"])

    @field_validator("allowed_paths")
    @classmethod
    def validate_allowed_paths(cls, v: list[str]) -> list[str]:
        if not v:
            raise ValueError("allowed_paths must not be empty")
        for p in v:
            if not p.startswith("/"):
                raise ValueError(f"allowed_paths entries must be absolute container paths: {p!r}")
        return v


class AgentConfig(BaseModel):

    id: str
    name: str

    llm: LLMConfig | None = None
    program_token_budget: int = Field(default=100000, gt=0, strict=True)
    docker: DockerRuntimeConfig = Field(default_factory=DockerRuntimeConfig)
    tool: ToolConfig = Field(default_factory=ToolConfig)
    idle_timeout_seconds: int = 600
    prototype: str | None = None
    spawned_by: str | None = None
    spawn_depth: int = 0

    mail_rescan_interval_seconds: float = Field(default=900.0, gt=0)

    @field_validator("id")
    @classmethod
    def validate_id(cls, v: str) -> str:
        if not v:
            raise ValueError("agent id is required")
        if not v.replace("-", "").replace("_", "").isalnum():
            raise ValueError("agent ID must be alphanumeric with hyphens/underscores only")
        return v

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        if not v:
            raise ValueError("agent name is required")
        return v




def yaml_load_file(filepath: Path) -> AgentConfig | None:
    try:
        data = yaml.safe_load(filepath.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or "agent" not in data:
            return None
        return AgentConfig.model_validate(data["agent"])
    except Exception:
        return None


def yaml_load_all(tlon_home: Path) -> dict[str, AgentConfig]:
    p = TlonPaths(home=tlon_home)
    home = p.tlon_home()
    agents: dict[str, AgentConfig] = {}
    if not home.exists():
        return agents
    for agent_dir in sorted(home.iterdir()):
        if not agent_dir.is_dir() or agent_dir.name == "shared":
            continue
        yaml_file = p.agent_config_file(agent_dir.name)
        if yaml_file.exists():
            agent = yaml_load_file(yaml_file)
            if agent:
                agents[agent.id] = agent
    return agents


def yaml_save(agent: AgentConfig, tlon_home: Path) -> None:
    p = TlonPaths(home=tlon_home)
    yaml_file = p.agent_config_file(agent.id)
    yaml_file.parent.mkdir(parents=True, exist_ok=True)
    data = {"agent": agent.model_dump(exclude_none=True)}
    yaml_file.write_text(
        yaml.dump(data, allow_unicode=True, sort_keys=False, default_flow_style=False, indent=2),
        encoding="utf-8",
    )
    p.agent_workspace_dir(agent.id).mkdir(parents=True, exist_ok=True)


def yaml_delete(agent_id: str, tlon_home: Path) -> None:
    import shutil

    p = TlonPaths(home=tlon_home)
    agent_home = p.agent_dir(agent_id)
    if not agent_home.exists():
        raise ValueError(f"Agent '{agent_id}' not found")
    shutil.rmtree(agent_home)


def yaml_exists(agent_id: str, tlon_home: Path) -> bool:
    p = TlonPaths(home=tlon_home)
    return p.agent_config_file(agent_id).exists()




class ConfigService(Component, Device, AgentInfoProvider):

    def __init__(
        self,
        event_bus: EventBus,
        tlon_home: Path,
    ):
        Component.__init__(self, name="ConfigService")
        Device.__init__(self, event_bus=event_bus, name="ConfigService")
        self._tlon_home = tlon_home
        self._agents: dict[str, AgentConfig] = {}
        logger.info("config_service_constructed")

    async def initialize(self) -> None:
        logger.info("config_load_started")
        self._load_all_agents()
        self._initialized = True
        logger.info("agents_loaded", agent_count=len(self._agents))

    async def shutdown(self) -> None:
        self.unsubscribe_all()
        self._initialized = False
        logger.info("config_service_shutdown")

    def _load_all_agents(self) -> None:
        self._agents = yaml_load_all(self._tlon_home)

    def _load_agent_file(self, filepath: Path) -> AgentConfig | None:
        data = yaml.safe_load(filepath.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or "agent" not in data:
            raise ValueError("Invalid structure: missing 'agent' key")
        return AgentConfig.model_validate(data["agent"])

    def get_agent(self, agent_id: str) -> AgentConfig | None:
        return self._agents.get(agent_id)

    def get_agent_by_name(self, name: str) -> AgentConfig | None:
        for agent in self._agents.values():
            if agent.name == name:
                return agent
        return None

    @property
    def agents(self) -> dict[str, AgentConfig]:
        return self._agents.copy()

    def get_all_ids(self) -> set[str]:
        return set(self._agents.keys())

    def get_config(self, agent_id: str) -> AgentConfig | None:
        return self._agents.get(agent_id)

    async def reload_agent(self, agent_id: str) -> bool:
        filepath = TlonPaths(home=self._tlon_home).agent_config_file(agent_id)
        if not filepath.exists():
            return False

        try:
            agent = self._load_agent_file(filepath)
            if agent:
                self._agents[agent_id] = agent
                await self.emit(
                    EventType.CONFIG_UPDATED,
                    {"agent_id": agent_id, "action": "reload"},
                )
                return True
        except Exception as e:
            logger.error("agent_reload_failed", agent_id=agent_id, error=str(e), exc_info=True)

        return False

    def save_agent(self, agent: AgentConfig, create_data_dir: bool = True) -> None:
        yaml_save(agent, self._tlon_home)
        self._agents[agent.id] = agent
        logger.info("agent_saved", agent_id=agent.id)

    def delete_agent(self, agent_id: str) -> None:
        yaml_delete(agent_id, self._tlon_home)
        self._agents.pop(agent_id, None)
        logger.info("agent_deleted", agent_id=agent_id)


__all__ = [
    "AgentInfoProvider",
    "LLMConfig",
    "DEFAULT_CONTEXT_WINDOW",
    "DockerRuntimeConfig",
    "ToolConfig",
    "AgentConfig",
    "ConfigService",
    "yaml_load_file",
    "yaml_load_all",
    "yaml_save",
    "yaml_delete",
    "yaml_exists",
]
