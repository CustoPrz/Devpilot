"""Wiring: builds the provider and source from settings. The only place that chooses them."""

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from devpilot.agents.code_review.agent import AgentConfig
from devpilot.agents.code_review.scripts import DEFAULT_SCRIPT, SCRIPTS
from devpilot.config import Settings
from devpilot.llm.fake import FAKE_MODEL, FakeProvider
from devpilot.llm.types import LLMProvider
from devpilot.sources.fixture import FixtureSource


def build_provider(settings: Settings) -> tuple[LLMProvider, AgentConfig]:
    if settings.llm_provider != "fake":
        # Deliberate: no live provider until a budget and limits are defined (ADR-0005).
        raise RuntimeError(f"LLM provider {settings.llm_provider!r} is not enabled.")
    provider = FakeProvider(SCRIPTS, DEFAULT_SCRIPT, latency_seconds=settings.fake_latency_seconds)
    return provider, AgentConfig(model=FAKE_MODEL)


@dataclass
class WorkerContext:
    sessions: async_sessionmaker[AsyncSession]
    settings: Settings
    provider: LLMProvider
    agent_config: AgentConfig
    source: FixtureSource

    @classmethod
    def build(
        cls, sessions: async_sessionmaker[AsyncSession], settings: Settings
    ) -> "WorkerContext":
        provider, config = build_provider(settings)
        return cls(sessions, settings, provider, config, FixtureSource(settings.fixtures_dir))
