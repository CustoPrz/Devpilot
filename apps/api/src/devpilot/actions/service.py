"""Proposals, approvals and rejections. Every query is scoped to the caller's workspace."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from devpilot.actions.models import ActionEvent, Approval, ProposedAction
from devpilot.actions.render import payload_hash, render_review
from devpilot.jobs import queue
from devpilot.reviews.models import Finding
from devpilot.runs.domain import RunStatus
from devpilot.runs.models import Run

EXECUTE_JOB = "execute_action"
PROPOSAL_TTL = timedelta(hours=24)
APPROVAL_TTL = timedelta(minutes=10)
OPEN = ("proposed", "approved", "executing")


@dataclass
class ActionError(Exception):
    """A refusal with a stable code the UI localises, and the HTTP status to answer with."""

    code: str
    status: int

    def __str__(self) -> str:
        return self.code


def now() -> datetime:
    return datetime.now(UTC)


async def append_event(
    s: AsyncSession,
    action_id: UUID,
    type_: str,
    actor_id: UUID | None = None,
    detail: dict[str, Any] | None = None,
) -> None:
    """Callers hold the action's row lock, so `seq` cannot race."""
    seq = (
        await s.execute(
            select(func.coalesce(func.max(ActionEvent.seq), 0)).where(
                ActionEvent.action_id == action_id
            )
        )
    ).scalar_one()
    s.add(
        ActionEvent(
            action_id=action_id, seq=seq + 1, type=type_, actor_id=actor_id, detail=detail or {}
        )
    )


async def propose_review(
    s: AsyncSession,
    workspace_id: UUID,
    run_id: UUID,
    finding_ids: list[UUID],
    user_id: UUID | None,
) -> ProposedAction:
    run = (
        await s.execute(
            select(Run).where(Run.id == run_id, Run.workspace_id == workspace_id).with_for_update()
        )
    ).scalar_one_or_none()
    if run is None:
        raise ActionError("not_found", 404)
    if run.status is not RunStatus.SUCCEEDED or not run.snapshot:
        raise ActionError("run_not_succeeded", 409)
    wanted = set(finding_ids)
    findings = list(
        (
            await s.execute(
                select(Finding).where(
                    Finding.run_id == run_id, Finding.id.in_(wanted), Finding.status == "kept"
                )
            )
        ).scalars()
    )
    if not findings or len(findings) != len(wanted):
        raise ActionError("invalid_findings", 422)

    source = run.input.get("source", "fixture")
    target: dict[str, Any] = (
        {
            "source": "github",
            "installation_id": int(run.input["installation_id"]),
            "repo": str(run.input["repo"]),
            "number": int(run.input["number"]),
        }
        if source == "github"
        else {"source": "fixture", "pr_id": str(run.input.get("pr_id"))}
    )
    action_id = uuid4()
    payload = render_review(
        action_id,
        findings,
        commit_id=str(run.snapshot["pr"]["head_sha"]),
        agent_version=run.agent_version,
        model=run.model,
    )
    digest = payload_hash(target, payload)

    existing = (
        await s.execute(
            select(ProposedAction).where(
                ProposedAction.run_id == run_id, ProposedAction.status.in_(OPEN)
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        # One open proposal per run: a second click returns it instead of creating a twin.
        same = sorted(c["path"] + str(c["line"]) for c in existing.payload["comments"]) == sorted(
            c["path"] + str(c["line"]) for c in payload["comments"]
        )
        if same:
            return existing
        raise ActionError("open_proposal_exists", 409)

    action = ProposedAction(
        id=action_id,
        workspace_id=workspace_id,
        run_id=run_id,
        kind="pr_review",
        target=target,
        payload=payload,
        payload_sha256=digest,
        status="proposed",
        expires_at=now() + PROPOSAL_TTL,
        created_by=user_id,
    )
    s.add(action)
    await s.flush()
    await append_event(s, action_id, "proposed", user_id, {"findings": len(findings)})
    return action


async def _locked(s: AsyncSession, workspace_id: UUID, action_id: UUID) -> ProposedAction:
    action = (
        await s.execute(
            select(ProposedAction)
            .where(ProposedAction.id == action_id, ProposedAction.workspace_id == workspace_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if action is None:
        raise ActionError("not_found", 404)
    return action


async def _expire_if_due(s: AsyncSession, action: ProposedAction) -> None:
    """Refuse a decision on an expired proposal; the caller records the expiry separately,
    because raising rolls this transaction back."""
    if action.status == "proposed" and action.expires_at <= now():
        raise ActionError("expired", 409)


async def mark_expired(s: AsyncSession, workspace_id: UUID, action_id: UUID) -> None:
    action = await _locked(s, workspace_id, action_id)
    if action.status == "proposed" and action.expires_at <= now():
        action.status = "expired"
        await append_event(s, action.id, "expired")


async def approve(
    s: AsyncSession,
    workspace_id: UUID,
    action_id: UUID,
    payload_sha256: str,
    user_id: UUID | None,
) -> ProposedAction:
    action = await _locked(s, workspace_id, action_id)
    await _expire_if_due(s, action)
    if action.status != "proposed":
        raise ActionError("not_pending", 409)
    if payload_sha256 != action.payload_sha256:
        # The client approved something other than what is stored: approve nothing.
        raise ActionError("hash_mismatch", 409)
    if action.target.get("source") != "github":
        raise ActionError("sample_target", 422)
    s.add(
        Approval(
            action_id=action.id,
            payload_sha256=action.payload_sha256,
            approved_by=user_id,
            expires_at=now() + APPROVAL_TTL,
        )
    )
    action.status = "approved"
    action.decided_by = user_id
    action.decided_at = now()
    await append_event(s, action.id, "approved", user_id, {"payload_sha256": payload_sha256})
    await queue.enqueue(
        s, EXECUTE_JOB, {"action_id": str(action.id)}, idempotency_key=f"action:{action.id}"
    )
    return action


async def reject(
    s: AsyncSession, workspace_id: UUID, action_id: UUID, user_id: UUID | None
) -> ProposedAction:
    action = await _locked(s, workspace_id, action_id)
    await _expire_if_due(s, action)
    if action.status != "proposed":
        raise ActionError("not_pending", 409)
    action.status = "rejected"
    action.decided_by = user_id
    action.decided_at = now()
    await append_event(s, action.id, "rejected", user_id)
    return action
