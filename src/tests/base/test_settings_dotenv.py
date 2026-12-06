import os
from pathlib import Path

import pytest

from tlon_foundation.paths import TlonPaths
from tlon_foundation.settings import Settings, load_process_env


def _home(tmp_path: Path, *, with_env: bool) -> TlonPaths:
    p = TlonPaths(home=tmp_path)
    if with_env:
        (tmp_path / ".env").write_text(
            "TLON_TEST_DOTENV_KEY=from_dotenv\nTLON_TEST_DOTENV_FALLBACK=from_dotenv\n",
            encoding="utf-8",
        )
    return p


class TestLoadProcessEnv:
    def test_real_env_var_not_overridden_by_dotenv(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        paths = _home(tmp_path, with_env=True)
        monkeypatch.setenv("TLON_TEST_DOTENV_KEY", "from_environment")
        monkeypatch.delenv("TLON_TEST_DOTENV_FALLBACK", raising=False)

        load_process_env(paths)

        assert os.environ["TLON_TEST_DOTENV_KEY"] == "from_environment"

    def test_dotenv_fills_missing_vars(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        paths = _home(tmp_path, with_env=True)
        monkeypatch.delenv("TLON_TEST_DOTENV_KEY", raising=False)
        monkeypatch.delenv("TLON_TEST_DOTENV_FALLBACK", raising=False)

        load_process_env(paths)

        assert os.environ["TLON_TEST_DOTENV_FALLBACK"] == "from_dotenv"

    def test_cwd_and_checkout_dotenv_are_ignored(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        paths = _home(tmp_path, with_env=False)
        cwd = tmp_path / "elsewhere"
        cwd.mkdir()
        (cwd / ".env").write_text("TLON_TEST_DOTENV_KEY=from_cwd\n", encoding="utf-8")
        monkeypatch.chdir(cwd)
        monkeypatch.delenv("TLON_TEST_DOTENV_KEY", raising=False)

        load_process_env(paths)

        assert "TLON_TEST_DOTENV_KEY" not in os.environ


class TestSettingsFromEnv:

    def test_reads_github_env_vars(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("GITHUB_WEBHOOK_SECRET", "whsec")
        monkeypatch.setenv("GITHUB_RECIPIENT", "human:alice")

        settings = Settings.from_env()

        assert settings.github_webhook_secret == "whsec"
        assert settings.github_recipient == "human:alice"

    def test_defaults_empty(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("GITHUB_WEBHOOK_SECRET", raising=False)
        monkeypatch.delenv("GITHUB_RECIPIENT", raising=False)

        settings = Settings.from_env()

        assert settings.github_webhook_secret == ""
        assert settings.github_recipient == ""


def test_settings_import_has_no_filesystem_side_effect(tmp_path: Path) -> None:
    import tlon_foundation.settings as settings_module

    assert not hasattr(settings_module, "_paths")
    assert not hasattr(settings_module, "_settings")
    assert not hasattr(settings_module, "get_settings")


@pytest.mark.parametrize("port", ["0", "-1", "65536"])
def test_gitea_invalid_port_rejected_before_runtime(
    monkeypatch: pytest.MonkeyPatch, port: str
) -> None:
    monkeypatch.setenv("TLON_GITEA_PORT", port)
    with pytest.raises(ValueError, match="TLON_GITEA_PORT"):
        Settings.from_env()


def test_gitea_port_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TLON_GITEA_PORT", "3100")
    settings = Settings.from_env()
    monkeypatch.setenv("TLON_GITEA_PORT", "3200")
    assert settings.gitea_port == 3100
