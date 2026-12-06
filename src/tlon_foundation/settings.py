import os
from dataclasses import dataclass

from dotenv import load_dotenv

from tlon_foundation.paths import TlonPaths


def load_process_env(paths: TlonPaths) -> None:
    env_file = paths.env_file()
    if env_file.exists():
        load_dotenv(env_file, override=False)


@dataclass(frozen=True)
class Settings:

    app_name: str
    log_level: str
    debug: bool
    otel_exporter_otlp_endpoint: str | None
    log_retention_days: int
    container_memory_budget: str
    arena_model: str
    github_webhook_secret: str
    github_recipient: str
    github_token: str
    gitea_port: int = 3000
    gitea_webhook_port: int = 3001

    def __post_init__(self) -> None:
        if not 1 <= self.gitea_port <= 65535:
            raise ValueError("TLON_GITEA_PORT must be between 1 and 65535")
        if not 1 <= self.gitea_webhook_port <= 65535:
            raise ValueError("TLON_GITEA_WEBHOOK_PORT must be between 1 and 65535")

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            app_name=os.getenv("APP_NAME", "Tlon"),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
            debug=os.getenv("DEBUG", "false").lower() == "true",
            otel_exporter_otlp_endpoint=os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"),
            log_retention_days=int(os.getenv("TLON_LOG_RETENTION_DAYS", "7")),
            container_memory_budget=os.getenv("TLON_CONTAINER_MEMORY_BUDGET", ""),
            arena_model=os.getenv("TLON_ARENA_MODEL", ""),
            github_webhook_secret=os.getenv("GITHUB_WEBHOOK_SECRET", ""),
            github_recipient=os.getenv("GITHUB_RECIPIENT", ""),
            github_token=os.getenv("GITHUB_TOKEN", ""),
            gitea_port=int(os.getenv("TLON_GITEA_PORT", "3000")),
            gitea_webhook_port=int(os.getenv("TLON_GITEA_WEBHOOK_PORT", "3001")),
        )
