"""Runtime configuration, read from environment variables (and an optional .env file)."""

from functools import lru_cache
from pathlib import Path

from pydantic import PostgresDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="DEVPILOT_", extra="ignore")

    env: str = "development"
    # Async SQLAlchemy URL, e.g. postgresql+asyncpg://user:pass@localhost:54329/devpilot
    database_url: PostgresDsn

    # Job queue
    job_lease_seconds: int = 60
    job_poll_interval_seconds: float = 1.0

    # Sources and providers. The scripted fake provider is always available. A local model
    # through Ollama is enabled by setting ollama_model (ADR-0009). Paid providers stay off
    # until a budget is defined (ADR-0005).
    fixtures_dir: Path = Path(__file__).resolve().parents[4] / "fixtures" / "prs"
    evals_dir: Path = Path(__file__).resolve().parents[4] / "evals"
    fake_latency_seconds: float = 0.8  # makes live progress visible in development
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str | None = None  # e.g. "qwen3:8b"; None disables the local provider
    ollama_context_tokens: int = 16_384
    ollama_timeout_seconds: float = 300.0

    # Public origin of the web app. OAuth redirects and cookies are on this origin; in
    # development Vite serves the app and proxies /api to the API.
    public_url: str = "http://127.0.0.1:5173"
    session_ttl_hours: int = 24 * 7
    cookie_secure: bool = False  # True behind HTTPS

    # GitHub App (ADR-0010). All of these are needed to enable GitHub; otherwise the app runs
    # in local mode with a single local workspace and only sample pull requests.
    github_app_id: str | None = None
    github_app_slug: str | None = None
    github_client_id: str | None = None
    github_client_secret: SecretStr | None = None
    github_private_key_path: Path | None = None
    github_webhook_secret: SecretStr | None = None
    github_api_url: str = "https://api.github.com"
    github_web_url: str = "https://github.com"

    @property
    def github_enabled(self) -> bool:
        return bool(
            self.github_app_id
            and self.github_app_slug
            and self.github_client_id
            and self.github_client_secret
            and self.github_private_key_path
        )

    @property
    def auth_mode(self) -> str:
        """ "github": sign-in required. "local": one local workspace, no sign-in."""
        return "github" if self.github_enabled else "local"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # values come from the environment
