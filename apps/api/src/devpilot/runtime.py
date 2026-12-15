"""Wiring: builds the providers and the source from settings. The only place that chooses them."""

from dataclasses import dataclass
from typing import Literal

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from devpilot.agents.code_review.agent import AgentConfig
from devpilot.agents.code_review.scripts import DEFAULT_SCRIPT, SCRIPTS
from devpilot.config import Settings
from devpilot.github.client import GitHubApp, GitHubOAuth
from devpilot.github.source import GitHubSource
from devpilot.llm.fake import FAKE_MODEL, FakeProvider
from devpilot.llm.ollama import OllamaProvider
from devpilot.llm.types import LLMProvider
from devpilot.sources.fixture import FixtureSource

ProviderId = Literal["fake", "ollama"]
DEFAULT_PROVIDER: ProviderId = "fake"


@dataclass(frozen=True)
class ProviderEntry:
    id: ProviderId
    kind: Literal["scripted", "local"]
    provider: LLMProvider
    agent_config: AgentConfig


def build_providers(settings: Settings) -> dict[str, ProviderEntry]:
    """Every provider this deployment may use. Paid providers are absent on purpose (ADR-0005)."""
    entries: dict[str, ProviderEntry] = {
        "fake": ProviderEntry(
            id="fake",
            kind="scripted",
            provider=FakeProvider(
                SCRIPTS, DEFAULT_SCRIPT, latency_seconds=settings.fake_latency_seconds
            ),
            agent_config=AgentConfig(model=FAKE_MODEL),
        )
    }
    if settings.ollama_model and not settings.demo:
        entries["ollama"] = ProviderEntry(
            id="ollama",
            kind="local",
            provider=OllamaProvider(
                settings.ollama_url,
                context_tokens=settings.ollama_context_tokens,
                timeout_seconds=settings.ollama_timeout_seconds,
            ),
            # Local tokens are free, so the budget is about runaway loops, not money: more
            # iterations for a smaller model, and a token ceiling well above one review.
            agent_config=AgentConfig(
                model=settings.ollama_model, max_iterations=12, max_total_tokens=200_000
            ),
        )
    return entries


def build_github(
    settings: Settings, transport: httpx.AsyncBaseTransport | None = None
) -> tuple[GitHubSource, GitHubOAuth] | None:
    """The GitHub source and sign-in flow, or None in local mode. Tests inject `transport`."""
    if not settings.github_enabled:
        return None
    assert settings.github_app_id is not None
    assert settings.github_client_id is not None
    assert settings.github_client_secret is not None
    assert settings.github_private_key_path is not None
    key = settings.github_private_key_path.read_text(encoding="utf-8")
    app = GitHubApp(
        settings.github_app_id, key, api_url=settings.github_api_url, transport=transport
    )
    oauth = GitHubOAuth(
        settings.github_client_id,
        settings.github_client_secret.get_secret_value(),
        web_url=settings.github_web_url,
        api_url=settings.github_api_url,
        transport=transport,
    )
    return GitHubSource(app), oauth


@dataclass
class WorkerContext:
    sessions: async_sessionmaker[AsyncSession]
    settings: Settings
    providers: dict[str, ProviderEntry]
    source: FixtureSource
    github: GitHubSource | None = None

    @classmethod
    def build(
        cls,
        sessions: async_sessionmaker[AsyncSession],
        settings: Settings,
        github_transport: httpx.AsyncBaseTransport | None = None,
    ) -> "WorkerContext":
        gh = build_github(settings, github_transport)
        return cls(
            sessions,
            settings,
            build_providers(settings),
            FixtureSource(settings.fixtures_dir),
            gh[0] if gh else None,
        )
