"""Gate: propose a review from findings, approve or reject it, follow its execution."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from devpilot.actions import service
from devpilot.actions.models import ActionEvent, ProposedAction
from devpilot.actions.service import ActionError
from devpilot.api.deps import Principal, get_principal, get_sessions
from devpilot.api.schemas import (
    ActionDetail,
    ActionEventOut,
    ActionStatus,
    ActionSummary,
    ActionTarget,
    ApproveActionRequest,
    CreateActionRequest,
    ReviewPayload,
)
from devpilot.auth.models import User
from devpilot.runs.models import Run

router = APIRouter(prefix="/api", tags=["actions"])
Sessions = Annotated[async_sessionmaker[AsyncSession], Depends(get_sessions)]
Caller = Annotated[Principal, Depends(get_principal)]


def _refuse(exc: ActionError) -> HTTPException:
    # The detail is a stable code; the UI localises it.
    return HTTPException(exc.status, exc.code)


def _status(action: ProposedAction) -> ActionStatus:
    if action.status == "proposed" and action.expires_at <= service.now():
        return "expired"
    return action.status  # type: ignore[return-value]


def _summary(action: ProposedAction, run: Run) -> ActionSummary:
    return ActionSummary(
        id=action.id,
        run_id=action.run_id,
        kind="pr_review",
        status=_status(action),
        target=ActionTarget.model_validate(action.target),
        pr_title=str(run.input.get("pr", {}).get("title", "")),
        comments=len(action.payload.get("comments", [])),
        created_at=action.created_at,
        expires_at=action.expires_at,
        decided_at=action.decided_at,
        executed_at=action.executed_at,
        external_url=action.external_url,
        error_code=action.error_code,
    )


async def _detail(s: AsyncSession, workspace_id: UUID, action_id: UUID) -> ActionDetail:
    row = (
        await s.execute(
            select(ProposedAction, Run)
            .join(Run, Run.id == ProposedAction.run_id)
            .where(ProposedAction.id == action_id, ProposedAction.workspace_id == workspace_id)
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
    action, run = row
    events = (
        await s.execute(
            select(ActionEvent, User.login)
            .outerjoin(User, User.id == ActionEvent.actor_id)
            .where(ActionEvent.action_id == action_id)
            .order_by(ActionEvent.seq)
        )
    ).all()
    return ActionDetail(
        **_summary(action, run).model_dump(),
        payload=ReviewPayload.model_validate(action.payload),
        payload_sha256=action.payload_sha256,
        events=[
            ActionEventOut(seq=e.seq, type=e.type, actor=login, detail=e.detail, at=e.created_at)
            for e, login in events
        ],
    )


@router.post("/runs/{run_id}/actions", status_code=status.HTTP_201_CREATED)
async def propose(
    run_id: UUID, body: CreateActionRequest, sessions: Sessions, caller: Caller
) -> ActionDetail:
    user_id = caller.user.id if caller.user else None
    try:
        async with sessions.begin() as s:
            action = await service.propose_review(
                s, caller.workspace_id, run_id, body.finding_ids, user_id
            )
            action_id = action.id
    except ActionError as exc:
        raise _refuse(exc) from exc
    async with sessions() as s:
        return await _detail(s, caller.workspace_id, action_id)


@router.get("/actions")
async def list_actions(
    sessions: Sessions,
    caller: Caller,
    filter: Literal["pending", "all"] = "pending",
    run_id: UUID | None = None,
) -> list[ActionSummary]:
    query = (
        select(ProposedAction, Run)
        .join(Run, Run.id == ProposedAction.run_id)
        .where(ProposedAction.workspace_id == caller.workspace_id)
        .order_by(ProposedAction.created_at.desc())
        .limit(100)
    )
    if run_id is not None:
        query = query.where(ProposedAction.run_id == run_id)
    async with sessions() as s:
        rows = (await s.execute(query)).all()
    items = [_summary(a, r) for a, r in rows]
    if filter == "pending":
        items = [i for i in items if i.status in ("proposed", "approved", "executing")]
    return items


@router.get("/actions/{action_id}")
async def get_action(action_id: UUID, sessions: Sessions, caller: Caller) -> ActionDetail:
    async with sessions() as s:
        return await _detail(s, caller.workspace_id, action_id)


@router.post("/actions/{action_id}/approve")
async def approve(
    action_id: UUID, body: ApproveActionRequest, sessions: Sessions, caller: Caller
) -> ActionDetail:
    user_id = caller.user.id if caller.user else None
    try:
        async with sessions.begin() as s:
            await service.approve(s, caller.workspace_id, action_id, body.payload_sha256, user_id)
    except ActionError as exc:
        if exc.code == "expired":
            async with sessions.begin() as s:
                await service.mark_expired(s, caller.workspace_id, action_id)
        raise _refuse(exc) from exc
    async with sessions() as s:
        return await _detail(s, caller.workspace_id, action_id)


@router.post("/actions/{action_id}/reject")
async def reject(action_id: UUID, sessions: Sessions, caller: Caller) -> ActionDetail:
    user_id = caller.user.id if caller.user else None
    try:
        async with sessions.begin() as s:
            await service.reject(s, caller.workspace_id, action_id, user_id)
    except ActionError as exc:
        if exc.code == "expired":
            async with sessions.begin() as s:
                await service.mark_expired(s, caller.workspace_id, action_id)
        raise _refuse(exc) from exc
    async with sessions() as s:
        return await _detail(s, caller.workspace_id, action_id)
