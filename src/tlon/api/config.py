from tlon_foundation.paths import TlonPaths
from tlon_members.config import (
    AgentConfig,
    ConfigService,
    LLMConfig,
    yaml_load_file,
    yaml_save,
)


class ConfigFacade:

    def __init__(self, *, config_service: ConfigService, tlon_paths: TlonPaths):
        self._config_service = config_service
        self._paths = tlon_paths

    def list_agent_configs(self) -> list[AgentConfig]:
        return list(self._config_service.agents.values())

    def load_agent(self, agent_id: str) -> AgentConfig | None:
        return yaml_load_file(self._paths.agent_config_file(agent_id))

    def update_llm(
        self,
        agent_id: str,
        *,
        model_name: str | None = None,
        use_provider_defaults: bool = False,
    ) -> AgentConfig | None:
        cfg = self.load_agent(agent_id)
        if cfg is None:
            return None
        base = cfg.llm if cfg.llm is not None else LLMConfig()
        update: dict[str, str | None] = {}
        if model_name:
            update["model_name"] = model_name
        if use_provider_defaults:
            update.update(api_base=None, context_window=None, max_output_tokens=None)
        cfg.llm = base.model_copy(update=update)
        yaml_save(cfg, self._paths.tlon_home())
        return cfg
