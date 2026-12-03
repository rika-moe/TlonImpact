import os
from pathlib import Path


def _resolve_tlon_home() -> Path:
    tlon_home = os.getenv("TLON_HOME")
    if tlon_home:
        path = Path(tlon_home).expanduser().resolve()
        if not path.is_dir():
            raise RuntimeError(
                f"TLON_HOME={tlon_home!r} 指向的目录不存在或不是目录；"
                f"显式设置的环境变量不会被静默忽略（请先创建该目录，或取消设置以使用默认 ~/.tlon）"
            )
        return path
    default = Path.home() / ".tlon"
    default.mkdir(parents=True, exist_ok=True)
    return default


class TlonPaths:

    def __init__(self, home: Path | str | None = None):
        self._home = Path(home) if home is not None else _resolve_tlon_home()


    def tlon_home(self) -> Path:
        return self._home

    def env_file(self) -> Path:
        return self._home / ".env"

    def webui_identity_file(self) -> Path:
        return self._home / "webui-identity.json"

    def initial_society_state_file(self) -> Path:
        return self._home / "initial-society.json"

    def initial_society_lock_file(self) -> Path:
        return self._home / "initial-society-lock.sqlite3"

    def initial_society_staging_dir(self) -> Path:
        return self._home / ".initial-society-staging"

    def shared_dir(self) -> Path:
        return self._home / "shared"

    def gitea_dir(self) -> Path:
        return self._home / "infrastructure" / "gitea"

    def gitea_data_dir(self) -> Path:
        return self.gitea_dir() / "data"

    def gitea_config_dir(self) -> Path:
        return self.gitea_dir() / "config"

    def gitea_mount_probe_file(self, nonce: str, *, config: bool, reply: bool = False) -> Path:
        directory = self.gitea_config_dir() if config else self.gitea_data_dir()
        return directory / (f".tlon-probe-{nonce}-reply" if reply else f".tlon-probe-{nonce}")

    def gitea_lock_file(self) -> Path:
        return self.gitea_dir().with_suffix(".lock")

    def gitea_state_file(self) -> Path:
        return self.gitea_dir() / "state.json"

    def gitea_credentials_file(self) -> Path:
        return self.gitea_dir() / "credentials.json"

    def gitea_operator_credentials_file(self) -> Path:
        return self.gitea_dir() / "operator-credentials.json"


    def agent_dir(self, agent_id: str) -> Path:
        return self._home / agent_id

    def agent_config_dir(self, agent_id: str) -> Path:
        return self._home / agent_id / "config"

    def agent_config_file(self, agent_id: str) -> Path:
        return self.agent_config_dir(agent_id) / "agent.yaml"

    def agent_workspace_dir(self, agent_id: str) -> Path:
        return self._home / agent_id / "workspace"

    def agent_tasks_file(self, agent_id: str) -> Path:
        return self.agent_dir(agent_id) / "tasks.jsonl"

    def agent_ledger_file(self, agent_id: str) -> Path:
        return self._home / agent_id / "ledger.jsonl"

    def agent_program_database_file(self, agent_id: str) -> Path:
        return self.agent_dir(agent_id) / "program.sqlite3"

    def agent_mail_dir(self, agent_id: str) -> Path:
        return self._home / agent_id / "mail"

    def member_mail_dir(self, member_id: str) -> Path:
        if member_id.startswith("human:"):
            username = member_id[len("human:") :]
            return self._home / f"human-{username}" / "mail"
        return self.agent_mail_dir(member_id)

    def mail_database_file(self) -> Path:
        return self.shared_dir() / "mail.sqlite3"


    def cron_file(self) -> Path:
        return self._home / "cron.yaml"


    def agent_identity_file(self, agent_id: str) -> Path:
        return self.agent_config_dir(agent_id) / "IDENTITY.md"

    def agent_soul_file(self, agent_id: str) -> Path:
        return self.agent_config_dir(agent_id) / "SOUL.md"

    def agent_rules_file(self, agent_id: str) -> Path:
        return self.agent_config_dir(agent_id) / "RULES.md"

    def agent_contacts_file(self, agent_id: str) -> Path:
        return self.agent_workspace_dir(agent_id) / "CONTACTS.md"

    def agent_behavior_file(self, agent_id: str) -> Path:
        return self._home / agent_id / "config" / "behavior.tlon"

    def agent_lessons_file(self, agent_id: str) -> Path:
        return self._home / agent_id / "config" / "LESSONS.md"


    def skills_dir(self) -> Path:
        return self._home / "skills"

    def agent_skills_dir(self, agent_id: str) -> Path:
        return self._home / agent_id / "skills"

    def agent_workspace_skills_dir(self, agent_id: str) -> Path:
        return self._home / agent_id / "workspace" / ".agents" / "skills"


    def prototypes_dir(self) -> Path:
        return self._home / "prototypes"

    def prototypes_staging_dir(self) -> Path:
        return self._home / "prototypes-staging"


    def traces_dir(self) -> Path:
        return self.shared_dir() / "traces"

    def logs_dir(self) -> Path:
        return self.shared_dir() / "logs"

    def spawn_quota_ledger_file(self) -> Path:
        return self.shared_dir() / "spawn-quota.json"
