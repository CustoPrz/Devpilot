"""Sign-in with GitHub (the GitHub App's user authorization), session info and sign-out.

The user's GitHub token lives only inside the callback: it identifies the user and lists the
installations they can access, then it is revoked. DevPilot keeps a session of its own.
"""

import hmac
import logging
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from devpilot.api.deps import get_oauth, get_sessions, get_settings_dep
from devpilot.auth import service as auth
from devpilot.config import Settings
from devpilot.github.client import GitHubError, GitHubOAuth

router = APIRouter(tags=["auth"])
log = logging.getLogger("devpilot.auth")
CALLBACK_PATH = "/api/auth/github/callback"
STATE_TTL_SECONDS = 600


class SessionUser(BaseModel):
    login: str
    name: str | None
    avatar_url: str | None


class SessionInfo(BaseModel):
    mode: Literal["local", "github"]
    user: SessionUser | None
    # Where to install the GitHub App on more repositories; None in local mode.
    install_url: str | None
    # True on the public demo: the UI shows a notice and explains recorded runs.
    demo: bool = False


@router.get("/api/session")
async def session_info(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings_dep)],
    sessions: Annotated[async_sessionmaker[AsyncSession], Depends(get_sessions)],
) -> SessionInfo:
    if settings.auth_mode == "local":
        return SessionInfo(mode="local", user=None, install_url=None, demo=settings.demo)
    async with sessions() as s:
        found = await auth.resolve_session(s, request.cookies.get(auth.SESSION_COOKIE))
    user = (
        SessionUser(login=found[0].login, name=found[0].name, avatar_url=found[0].avatar_url)
        if found
        else None
    )
    return SessionInfo(
        mode="github",
        user=user,
        install_url=f"{settings.github_web_url}/apps/{settings.github_app_slug}/installations/new",
    )


def _cookie(response: Response, settings: Settings, name: str, value: str, max_age: int) -> None:
    response.set_cookie(
        name,
        value,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


@router.get("/api/auth/github/login")
async def login(
    settings: Annotated[Settings, Depends(get_settings_dep)],
    oauth: Annotated[GitHubOAuth, Depends(get_oauth)],
) -> RedirectResponse:
    state = auth.new_token()
    response = RedirectResponse(
        oauth.authorize_url(state, settings.public_url + CALLBACK_PATH), status_code=302
    )
    _cookie(response, settings, auth.STATE_COOKIE, state, STATE_TTL_SECONDS)
    return response


def _to_app(settings: Settings, path: str) -> RedirectResponse:
    return RedirectResponse(settings.public_url + path, status_code=302)


@router.get(CALLBACK_PATH)
async def callback(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings_dep)],
    oauth: Annotated[GitHubOAuth, Depends(get_oauth)],
    sessions: Annotated[async_sessionmaker[AsyncSession], Depends(get_sessions)],
    code: str | None = None,
    state: str | None = None,
    setup_action: str | None = None,
) -> RedirectResponse:
    expected = request.cookies.get(auth.STATE_COOKIE)
    if state is None and setup_action is not None:
        # GitHub's post-installation redirect carries no state of ours. Never accept that
        # code; start a proper sign-in, which GitHub approves at once.
        return _to_app(settings, "/api/auth/github/login")
    if not code or not state or not expected or not hmac.compare_digest(state, expected):
        return _to_app(settings, "/signin?error=state")

    try:
        token = await oauth.exchange_code(code, settings.public_url + CALLBACK_PATH)
    except GitHubError:
        return _to_app(settings, "/signin?error=exchange")
    try:
        gh_user = await oauth.user(token)
        installations = await oauth.installations(token)
    except GitHubError:
        return _to_app(settings, "/signin?error=github")
    finally:
        await oauth.revoke(token)

    async with sessions.begin() as s:
        user, workspace_id = await auth.upsert_user(s, gh_user)
        await auth.link_installations(s, workspace_id, installations)
        raw = await auth.create_session(s, user.id, timedelta(hours=settings.session_ttl_hours))
    log.info("user %s signed in", user.login)

    response = _to_app(settings, "/runs")
    _cookie(response, settings, auth.SESSION_COOKIE, raw, settings.session_ttl_hours * 3600)
    response.delete_cookie(auth.STATE_COOKIE, path="/")
    return response


@router.post("/api/auth/logout", status_code=204)
async def logout(
    request: Request,
    sessions: Annotated[async_sessionmaker[AsyncSession], Depends(get_sessions)],
) -> Response:
    async with sessions.begin() as s:
        await auth.end_session(s, request.cookies.get(auth.SESSION_COOKIE))
    response = Response(status_code=204)
    response.delete_cookie(auth.SESSION_COOKIE, path="/")
    return response
