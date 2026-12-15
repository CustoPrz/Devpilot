"""Run use cases. State changes and their events are written in one transaction."""

from typing import Any
from uuid import UUID

from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession

from devpilot.runs.domain import TERMINAL, RunStatus, ensure_transition
from devpilot.runs.models import Run, RunEvent


class ConcurrentUpdateError(Exception):
    """Someone else changed the run's status between our read and our write."""


class RunNotFoundError(Exception):
    pass


async def append_event(
    session: AsyncSession, run_id: UUID, type_: str, payload: dict[str, Any] | None = None
) -> RunEvent:
    # Atomically reserve the next sequence number on the run row (row lock, no gaps).
    seq = (
        await session.execute(
            update(Run)
            .where(Run.id == run_id)
            .values(last_event_seq=Run.last_event_seq + 1)
            .returning(Run.last_event_seq)
        )
    ).scalar_one()
    event = RunEvent(run_id=run_id, seq=seq, type=type_, payload=payload or {})
    session.add(event)
    await session.flush()
    return event


async def transition(
    session: AsyncSession,
    run_id: UUID,
    expected: RunStatus,
    target: RunStatus,
    *,
    error: str | None = None,
) -> None:
    """Move a run from `expected` to `target`, or fail loudly.

    Optimistic concurrency: the UPDATE only matches if the status is still `expected`,
    so two actors racing on the same run cannot both succeed.
    """
    ensure_transition(expected, target)
    values: dict[str, Any] = {"status": target}
    if target is RunStatus.RUNNING:
        values["started_at"] = func.now()
    if target in TERMINAL:
        values["finished_at"] = func.now()
    if error is not None:
        values["error"] = error

    result = await session.execute(
        update(Run).where(Run.id == run_id, Run.status == expected).values(**values)
    )
    if result.rowcount == 0:  # type: ignore[attr-defined]
        if await session.get(Run, run_id) is None:
            raise RunNotFoundError(run_id)
        raise ConcurrentUpdateError(f"Run {run_id} is no longer {expected}")
    await append_event(
        session, run_id, "status_changed", {"from": expected.value, "to": target.value}
    )
