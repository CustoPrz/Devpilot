"""Sessions, users and the installations they can access."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from devpilot.auth.models import User, UserSession
from devpilot.github.models import Installation
from devpilot.runs.models import Workspace

SESSION_COOKIE = "devpilot_session"
STATE_COOKIE = "devpilot_oauth_state"


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


async def create_session(s: AsyncSession, user_id: UUID, ttl: timedelta) -> str:
    raw = new_token()
    now = datetime.now(UTC)
    s.add(
        UserSession(
            token_hash=hash_token(raw), user_id=user_id, created_at=now, expires_at=now + ttl
        )
    )
    return raw


async def resolve_session(s: AsyncSession, raw: str | None) -> tuple[User, UUID] | None:
    """The signed-in user and their workspace, or None for a missing or expired session."""
    if not raw:
        return None
    row = (
        await s.execute(
            select(User, Workspace.id)
            .join(UserSession, UserSession.user_id == User.id)
            .join(Workspace, Workspace.owner_id == User.id)
            .where(
                UserSession.token_hash == hash_token(raw),
                UserSession.expires_at > datetime.now(UTC),
            )
        )
    ).first()
    return (row[0], row[1]) if row else None


async def end_session(s: AsyncSession, raw: str | None) -> None:
    if raw:
        await s.execute(delete(UserSession).where(UserSession.token_hash == hash_token(raw)))


async def upsert_user(s: AsyncSession, gh_user: dict[str, Any]) -> tuple[User, UUID]:
    """Create or refresh the user from GitHub's profile, with their own workspace."""
    github_id = int(gh_user["id"])
    user = (await s.execute(select(User).where(User.github_id == github_id))).scalar_one_or_none()
    if user is None:
        user = User(github_id=github_id, login=str(gh_user["login"]))
        s.add(user)
    user.login = str(gh_user["login"])
    user.name = gh_user.get("name")
    user.avatar_url = gh_user.get("avatar_url")
    await s.flush()
    workspace_id = (
        await s.execute(select(Workspace.id).where(Workspace.owner_id == user.id))
    ).scalar_one_or_none()
    if workspace_id is None:
        ws = Workspace(name=user.login, owner_id=user.id)
        s.add(ws)
        await s.flush()
        workspace_id = ws.id
    return user, workspace_id


async def link_installations(
    s: AsyncSession, workspace_id: UUID, installations: list[dict[str, Any]]
) -> list[int]:
    """Record the installations GitHub says this user can access, linked to their workspace.

    An installation already linked to another workspace keeps its link: a second user of the
    same organisation does not take it over. Sharing one installation between workspaces
    needs team workspaces, which are out of scope for now.
    """
    linked: list[int] = []
    for inst in installations:
        account = inst.get("account") or {}
        stmt = (
            insert(Installation)
            .values(
                id=int(inst["id"]),
                workspace_id=workspace_id,
                account_login=str(account.get("login", "")),
                account_type=str(account.get("type", "")),
                suspended_at=inst.get("suspended_at"),
                removed_at=None,
            )
            .on_conflict_do_update(
                index_elements=[Installation.id],
                set_={
                    "account_login": str(account.get("login", "")),
                    "account_type": str(account.get("type", "")),
                    "suspended_at": inst.get("suspended_at"),
                    "removed_at": None,
                    "updated_at": datetime.now(UTC),
                },
            )
            .returning(Installation.workspace_id)
        )
        owner = (await s.execute(stmt)).scalar_one()
        if owner is None:
            await s.execute(
                update(Installation)
                .where(Installation.id == int(inst["id"]))
                .values(workspace_id=workspace_id)
            )
            owner = workspace_id
        if owner == workspace_id:
            linked.append(int(inst["id"]))
    return linked


async def active_installations(s: AsyncSession, workspace_id: UUID) -> list[Installation]:
    rows = await s.execute(
        select(Installation)
        .where(
            Installation.workspace_id == workspace_id,
            Installation.removed_at.is_(None),
            Installation.suspended_at.is_(None),
        )
        .order_by(Installation.account_login)
    )
    return list(rows.scalars().all())
