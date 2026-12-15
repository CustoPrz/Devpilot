"""Request-scoped dependencies."""

from uuid import UUID

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from devpilot.runs.models import Workspace
from devpilot.runtime import ProviderEntry
from devpilot.sources.fixture import FixtureSource

DEFAULT_WORKSPACE = "personal"


def get_sessions(request: Request) -> async_sessionmaker[AsyncSession]:
    sessions: async_sessionmaker[AsyncSession] = request.app.state.sessions
    return sessions


def get_source(request: Request) -> FixtureSource:
    source: FixtureSource = request.app.state.source
    return source


def get_providers(request: Request) -> dict[str, ProviderEntry]:
    providers: dict[str, ProviderEntry] = request.app.state.providers
    return providers


def get_workspace_id(request: Request) -> UUID:
    """Single-user MVP: everything belongs to one workspace. Authentication arrives in Slice 2,
    and this becomes "the workspace of the authenticated user" without touching the routes."""
    workspace_id: UUID = request.app.state.workspace_id
    return workspace_id


async def ensure_default_workspace(sessions: async_sessionmaker[AsyncSession]) -> UUID:
    async with sessions.begin() as s:
        existing = (
            await s.execute(
                select(Workspace.id)
                .where(Workspace.name == DEFAULT_WORKSPACE)
                .order_by(Workspace.created_at)
                .limit(1)
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        ws = Workspace(name=DEFAULT_WORKSPACE)
        s.add(ws)
        await s.flush()
        return ws.id
