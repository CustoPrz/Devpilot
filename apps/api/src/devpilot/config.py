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

    # Sources and providers (ADR-0005: only the fake provider exists until a budget is set)
    fixtures_dir: Path = Path(__file__).resolve().parents[4] / "fixtures" / "prs"
    llm_provider: str = "fake"
    fake_latency_seconds: float = 0.8  # makes live progress visible in development


@lru_cache
def get_settings() -> Settings:
    return Settings()  # values come from the environment
