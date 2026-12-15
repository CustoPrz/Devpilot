"""Runtime configuration, read from environment variables (and an optional .env file)."""

from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import PostgresDsn, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="DEVPILOT_", extra="ignore")

    env: str = "development"
    # Async SQLAlchemy URL, e.g. postgresql+asyncpg://user:pass@localhost:54329/devpilot.
    # A plain postgres:// URL from a hosting provider is accepted and converted.
    database_url: PostgresDsn

    @field_validator("database_url", mode="before")
    @classmethod
    def _asyncpg_url(cls, value: object) -> object:
        """Accept the libpq-style URLs hosted Postgres providers hand out (postgres://...,
        ?sslmode=require) and turn them into what SQLAlchemy's asyncpg driver expects."""
        if not isinstance(value, str):
            return value
        parts = urlsplit(value)
        scheme = parts.scheme
        if scheme in ("postgres", "postgresql"):
            scheme = "postgresql+asyncpg"
        query = dict(parse_qsl(parts.query))
        sslmode = query.pop("sslmode", None)
        query.pop("channel_binding", None)  # libpq-only; asyncpg negotiates SCRAM itself
        if sslmode in ("require", "verify-ca", "verify-full") and "ssl" not in query:
            query["ssl"] = "require"
        return urlunsplit((scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))

    # Public demo (docs/deployment.md): no GitHub, scripted reviewer only, worker inside the
    # API process, write rate limits, and recorded real runs loaded from demo/recorded.json.
    demo: bool = False
    worker_in_process: bool = False
    # Built web app to serve from the API (single origin in production); None in development.
    static_dir: Path | None = None
    demo_seed_file: Path = Path(__file__).resolve().parents[4] / "demo" / "recorded.json"
    demo_writes_per_hour: int = 30  # per client
    demo_writes_per_hour_total: int = 300
    demo_max_open_jobs: int = 20
    demo_retention_hours: int = 24  # visitor-created runs and evaluations are pruned after this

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
        if self.demo:
            return False  # a public demo never holds GitHub credentials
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
