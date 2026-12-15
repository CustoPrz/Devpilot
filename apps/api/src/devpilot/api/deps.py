"""Request-scoped dependencies: database, sources, providers and the current principal."""

from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from devpilot.auth import service as auth
from devpilot.auth.models import User
from devpilot.config import Settings
from devpilot.github.client import GitHubOAuth
from devpilot.github.source import GitHubSource
from devpilot.runs.models import Workspace
from devpilot.runtime import ProviderEntry
from devpilot.sources.fixture import FixtureSource

LOCAL_WORKSPACE = "personal"


def get_settings_dep(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_sessions(request: Request) -> async_sessionmaker[AsyncSession]:
    sessions: async_sessionmaker[AsyncSession] = request.app.state.sessions
    return sessions


def get_source(request: Request) -> FixtureSource:
    source: FixtureSource = request.app.state.source
    return source


def get_providers(request: Request) -> dict[str, ProviderEntry]:
    providers: dict[str, ProviderEntry] = request.app.state.providers
    return providers


def get_github(request: Request) -> GitHubSource:
    github: GitHubSource | None = request.app.state.github
    if github is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "GitHub is not configured.")
    return github


def get_oauth(request: Request) -> GitHubOAuth:
    oauth: GitHubOAuth | None = request.app.state.oauth
    if oauth is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "GitHub is not configured.")
    return oauth


@dataclass(frozen=True)
class Principal:
    workspace_id: UUID
    user: User | None  # None in local mode


async def get_principal(request: Request) -> Principal:
    """Who is calling. Local mode: the single local workspace. GitHub mode: a valid session."""
    settings = get_settings_dep(request)
    if settings.auth_mode == "local":
        workspace_id: UUID | None = request.app.state.workspace_id
        if workspace_id is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Database unavailable.")
        return Principal(workspace_id=workspace_id, user=None)
    async with get_sessions(request)() as s:
        found = await auth.resolve_session(s, request.cookies.get(auth.SESSION_COOKIE))
    if found is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in required.")
    user, workspace_id = found
    return Principal(workspace_id=workspace_id, user=user)


def get_workspace_id(principal: Annotated[Principal, Depends(get_principal)]) -> UUID:
    return principal.workspace_id


async def ensure_local_workspace(sessions: async_sessionmaker[AsyncSession]) -> UUID:
    async with sessions.begin() as s:
        existing = (
            await s.execute(
                select(Workspace.id)
                .where(Workspace.name == LOCAL_WORKSPACE, Workspace.owner_id.is_(None))
                .order_by(Workspace.created_at)
                .limit(1)
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        ws = Workspace(name=LOCAL_WORKSPACE)
        s.add(ws)
        await s.flush()
        return ws.id
