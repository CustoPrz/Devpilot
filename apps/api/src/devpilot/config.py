"""Runtime configuration, read from environment variables (and an optional .env file)."""

from functools import lru_cache
from pathlib import Path

from pydantic import PostgresDsn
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
    fake_latency_seconds: float = 0.8  # makes live progress visible in development
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str | None = None  # e.g. "qwen3:8b"; None disables the local provider
    ollama_context_tokens: int = 16_384
    ollama_timeout_seconds: float = 300.0


@lru_cache
def get_settings() -> Settings:
    return Settings()  # values come from the environment
