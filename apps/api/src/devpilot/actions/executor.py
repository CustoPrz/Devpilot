"""Executes approved actions. Effectively-once on top of an at-least-once queue (ADR-0011).

- The approval row is consumed with a conditional UPDATE: only one attempt can ever start.
- An attempt that died after posting is detected through a marker in the review body.
- The write token is scoped to pull_requests:write and minted here only.
"""

import logging
from typing import Any
from uuid import UUID

from sqlalchemy import select, update

from devpilot.actions.models import Approval, ProposedAction
from devpilot.actions.render import marker
from devpilot.actions.service import append_event, now
from devpilot.github.client import (
    REVIEW_WRITE,
    GitHubError,
    GitHubNotFoundError,
    GitHubPermissionError,
)
from devpilot.jobs.models import Job
from devpilot.runtime import WorkerContext

log = logging.getLogger("devpilot.actions")
FINAL = ("executed", "failed", "rejected", "expired")


async def handle_execute_action(job: Job, ctx: WorkerContext) -> None:
    action_id = UUID(job.payload["action_id"])
    if not await _begin(ctx, action_id):
        return
    async with ctx.sessions() as s:
        action = await s.get(ProposedAction, action_id)
        assert action is not None
        target, payload = dict(action.target), dict(action.payload)
    if ctx.github is None:
        await _finish(ctx, action_id, "failed", error_code="github_error")
        return
    app = ctx.github.app
    installation, repo, number = target["installation_id"], target["repo"], target["number"]
    try:
        pr = (await app.get(installation, f"/repos/{repo}/pulls/{number}")).json()
        if pr["head"]["sha"] != payload["commit_id"]:
            await _finish(ctx, action_id, "failed", error_code="stale_head")
            return
        existing = await _posted_before(ctx, installation, repo, number, action_id)
        if existing is not None:
            await _finish(ctx, action_id, "executed", review=existing, recovered=True)
            return
        response = await app.post(
            installation,
            f"/repos/{repo}/pulls/{number}/reviews",
            payload,
            permissions=REVIEW_WRITE,
        )
        await _finish(ctx, action_id, "executed", review=response.json())
    except GitHubPermissionError:
        await _finish(ctx, action_id, "failed", error_code="permission_missing")
    except GitHubNotFoundError:
        await _finish(ctx, action_id, "failed", error_code="target_missing")
    except GitHubError as exc:
        if exc.status == 422:
            await _finish(ctx, action_id, "failed", error_code="github_rejected")
        elif job.attempts < job.max_attempts:
            raise  # transient: retried; the marker check prevents a double post
        else:
            await _finish(ctx, action_id, "failed", error_code="github_error")


async def _begin(ctx: WorkerContext, action_id: UUID) -> bool:
    """Consume the approval once. Returns False when there is nothing (more) to do."""
    async with ctx.sessions.begin() as s:
        action = (
            await s.execute(
                select(ProposedAction).where(ProposedAction.id == action_id).with_for_update()
            )
        ).scalar_one()
        if action.status in FINAL:
            return False  # duplicate delivery
        if action.status == "executing":
            await append_event(s, action_id, "attempt_restarted")
            return True  # an earlier attempt died; the marker check makes resuming safe
        consumed = (
            await s.execute(
                update(Approval)
                .where(
                    Approval.action_id == action_id,
                    Approval.consumed_at.is_(None),
                    Approval.expires_at > now(),
                    Approval.payload_sha256 == action.payload_sha256,
                )
                .values(consumed_at=now())
                .returning(Approval.action_id)
            )
        ).scalar_one_or_none()
        if consumed is None:
            action.status = "failed"
            action.error_code = "approval_expired"
            await append_event(s, action_id, "failed", detail={"code": "approval_expired"})
            return False
        action.status = "executing"
        await append_event(s, action_id, "executing")
    return True


async def _posted_before(
    ctx: WorkerContext, installation: int, repo: str, number: int, action_id: UUID
) -> dict[str, Any] | None:
    assert ctx.github is not None
    reviews = await ctx.github.app.get_paginated(
        installation, f"/repos/{repo}/pulls/{number}/reviews"
    )
    tag = marker(action_id)
    return next((r for r in reviews if tag in (r.get("body") or "")), None)


async def _finish(
    ctx: WorkerContext,
    action_id: UUID,
    status: str,
    *,
    error_code: str | None = None,
    review: dict[str, Any] | None = None,
    recovered: bool = False,
) -> None:
    async with ctx.sessions.begin() as s:
        action = (
            await s.execute(
                select(ProposedAction).where(ProposedAction.id == action_id).with_for_update()
            )
        ).scalar_one()
        if action.status != "executing":
            return
        action.status = status
        action.error_code = error_code
        detail: dict[str, Any] = {}
        if review is not None:
            action.executed_at = now()
            action.external_id = int(review["id"])
            action.external_url = str(review.get("html_url") or "")
            detail = {"review_id": action.external_id, "recovered": recovered}
        if error_code:
            detail["code"] = error_code
            log.warning("action %s failed: %s", action_id, error_code)
        await append_event(s, action_id, status, detail=detail)
