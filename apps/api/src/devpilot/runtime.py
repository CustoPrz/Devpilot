"""Wiring: builds the providers and the source from settings. The only place that chooses them."""

from dataclasses import dataclass
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from devpilot.agents.code_review.agent import AgentConfig
from devpilot.agents.code_review.scripts import DEFAULT_SCRIPT, SCRIPTS
from devpilot.config import Settings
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
    if settings.ollama_model:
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


@dataclass
class WorkerContext:
    sessions: async_sessionmaker[AsyncSession]
    settings: Settings
    providers: dict[str, ProviderEntry]
    source: FixtureSource

    @classmethod
    def build(
        cls, sessions: async_sessionmaker[AsyncSession], settings: Settings
    ) -> "WorkerContext":
        return cls(
            sessions, settings, build_providers(settings), FixtureSource(settings.fixtures_dir)
        )
