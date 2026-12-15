"""GitHub repositories and pull requests visible to the workspace, and the webhook receiver."""

import asyncio
import json
import logging
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from devpilot.api.deps import get_github, get_sessions, get_settings_dep, get_workspace_id
from devpilot.api.schemas import PullRequestRef
from devpilot.auth import service as auth
from devpilot.config import Settings
from devpilot.github.client import GitHubError, GitHubNotFoundError, check_repo_name
from devpilot.github.source import GitHubSource
from devpilot.github.webhooks import apply_event, record_delivery, signature_is_valid

router = APIRouter(tags=["github"])
log = logging.getLogger("devpilot.github")
Sessions = Annotated[async_sessionmaker[AsyncSession], Depends(get_sessions)]
WorkspaceId = Annotated[UUID, Depends(get_workspace_id)]
GitHub = Annotated[GitHubSource, Depends(get_github)]


class Repo(BaseModel):
    installation_id: int
    account: str
    full_name: str
    private: bool


class ReposResponse(BaseModel):
    repos: list[Repo]
    # Installations whose repositories could not be listed right now (GitHub error).
    unavailable: list[str]


async def require_installation(sessions: Sessions, workspace_id: UUID, installation_id: int) -> str:
    """The installation's account if this workspace may use it; 404 otherwise."""
    async with sessions() as s:
        active = await auth.active_installations(s, workspace_id)
    match = next((i for i in active if i.id == installation_id), None)
    if match is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Installation not found.")
    return match.account_login


@router.get("/api/github/repos")
async def list_repos(
    sessions: Sessions, workspace_id: WorkspaceId, github: GitHub
) -> ReposResponse:
    async with sessions() as s:
        installations = await auth.active_installations(s, workspace_id)

    async def one(inst_id: int, account: str) -> tuple[str, list[Repo] | None]:
        try:
            repos = await github.list_repos(inst_id)
        except GitHubError:
            log.warning("could not list repositories of installation %s", inst_id)
            return account, None
        return account, [
            Repo(installation_id=inst_id, account=account, full_name=r.full_name, private=r.private)
            for r in repos
        ]

    results = await asyncio.gather(*(one(i.id, i.account_login) for i in installations))
    repos = [r for _, batch in results if batch for r in batch]
    return ReposResponse(
        repos=sorted(repos, key=lambda r: r.full_name.lower()),
        unavailable=[account for account, batch in results if batch is None],
    )


@router.get("/api/github/pulls")
async def list_pulls(
    sessions: Sessions,
    workspace_id: WorkspaceId,
    github: GitHub,
    installation_id: Annotated[int, Query(ge=1)],
    repo: Annotated[str, Query(min_length=3, max_length=201)],
) -> list[PullRequestRef]:
    await require_installation(sessions, workspace_id, installation_id)
    try:
        check_repo_name(repo)
        pulls = await github.list_pulls(installation_id, repo)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except GitHubNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Repository not found.") from exc
    except GitHubError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return [PullRequestRef.model_validate(p.model_dump()) for p in pulls]


class WebhookResult(BaseModel):
    result: Literal["processed", "duplicate", "ignored"]
    detail: str


@router.post("/api/webhooks/github")
async def webhook(
    request: Request,
    sessions: Sessions,
    settings: Annotated[Settings, Depends(get_settings_dep)],
) -> WebhookResult:
    secret = settings.github_webhook_secret
    if secret is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Webhooks are not configured.")
    body = await request.body()
    if not signature_is_valid(
        secret.get_secret_value(), body, request.headers.get("X-Hub-Signature-256")
    ):
        # Same answer for a missing and a wrong signature; nothing is parsed or stored.
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid signature.")
    event = request.headers.get("X-GitHub-Event", "")
    delivery = request.headers.get("X-GitHub-Delivery", "")
    if not event or not delivery:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Missing GitHub headers.")
    if event == "ping":
        return WebhookResult(result="ignored", detail="ping")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Body is not JSON.") from exc

    async with sessions.begin() as s:
        if not await record_delivery(s, delivery, event, payload):
            return WebhookResult(result="duplicate", detail=delivery)
        detail = await apply_event(s, event, payload)
    return WebhookResult(result="processed", detail=detail)
