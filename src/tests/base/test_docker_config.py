import pytest
from pydantic import ValidationError

from tlon_foundation.docker_config import DockerRuntimeConfig
from tlon_members.config import AgentConfig


class TestDockerEnabled:
    def test_default_is_enabled(self) -> None:
        assert DockerRuntimeConfig().enabled is True

    @pytest.mark.parametrize("enabled", [False, True])
    def test_accepts_declared_switch(self, enabled: bool) -> None:
        assert DockerRuntimeConfig(enabled=enabled).enabled is enabled

    def test_rejects_legacy_level_field(self) -> None:
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            DockerRuntimeConfig(level=True)  # type: ignore[call-arg]


def test_new_members_default_to_gitea() -> None:
    assert AgentConfig(id="new-member", name="New member").docker.network_mode == "gitea"


def test_explicit_offline_configuration_is_preserved() -> None:
    config = AgentConfig(
        id="offline", name="Offline", docker=DockerRuntimeConfig(network_mode="none")
    )
    assert config.docker.network_mode == "none"
