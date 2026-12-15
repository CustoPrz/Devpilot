"""A small, durable job queue on PostgreSQL (ADR-0003).

Guarantees:
- **At-least-once delivery.** A job is retried until it is completed or exhausts its attempts.
  Handlers must therefore be idempotent; side effects are protected by their own keys.
- **One owner at a time.** Workers claim with `FOR UPDATE SKIP LOCKED` and hold a lease.
- **Fencing.** Every state change after a claim checks `locked_by`, so a worker whose
  lease expired (and whose job was reclaimed) cannot complete or fail it afterwards.
- **Database time only.** Leases and backoff use `now()` from Postgres, never worker clocks.
"""

import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from devpilot.jobs.models import Job, JobStatus


class LeaseLostError(Exception):
    """The worker no longer owns the job (lease expired and it was reclaimed)."""


@dataclass(frozen=True)
class BackoffPolicy:
    base_seconds: float = 5.0
    cap_seconds: float = 300.0
    jitter_ratio: float = 0.1
    rand: Callable[[], float] = random.random  # injectable for deterministic tests

    def delay(self, attempt: int) -> timedelta:
        """Exponential backoff for the given (1-based) failed attempt, capped, with jitter."""
        raw = min(self.base_seconds * 2 ** (attempt - 1), self.cap_seconds)
        return timedelta(seconds=raw * (1 + self.jitter_ratio * self.rand()))


async def enqueue(
    session: AsyncSession,
    kind: str,
    payload: dict[str, Any] | None = None,
    *,
    idempotency_key: str | None = None,
    max_attempts: int = 3,
) -> UUID:
    """Insert a job; with an idempotency key, a duplicate returns the original job's id.

    Call it inside the same transaction that changes domain state ("transactional enqueue"):
    either both are committed or neither is.
    """
    stmt = (
        insert(Job)
        .values(
            kind=kind,
            payload=payload or {},
            idempotency_key=idempotency_key,
            max_attempts=max_attempts,
        )
        .on_conflict_do_nothing(index_elements=["idempotency_key"])
        .returning(Job.id)
    )
    job_id = (await session.execute(stmt)).scalar_one_or_none()
    if job_id is None:  # conflict: the job already exists
        job_id = (
            await session.execute(select(Job.id).where(Job.idempotency_key == idempotency_key))
        ).scalar_one()
    return job_id


async def claim(
    session: AsyncSession, worker_id: str, lease: timedelta, kinds: list[str] | None = None
) -> Job | None:
    """Atomically take the oldest runnable job, or None. Never blocks on other workers."""
    candidate = (
        select(Job.id)
        .where(Job.status == JobStatus.QUEUED, Job.run_after <= func.now())
        .order_by(Job.run_after)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if kinds:
        candidate = candidate.where(Job.kind.in_(kinds))
    stmt = (
        update(Job)
        .where(Job.id == candidate.scalar_subquery())
        .values(
            status=JobStatus.RUNNING,
            attempts=Job.attempts + 1,
            locked_by=worker_id,
            locked_until=func.now() + lease,
        )
        .returning(Job)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def heartbeat(session: AsyncSession, job_id: UUID, worker_id: str, lease: timedelta) -> None:
    """Extend the lease of a long-running job. Raises if the job was lost."""
    await _owned_update(session, job_id, worker_id, locked_until=func.now() + lease)


async def complete(session: AsyncSession, job_id: UUID, worker_id: str) -> None:
    await _owned_update(
        session, job_id, worker_id, status=JobStatus.DONE, locked_by=None, locked_until=None
    )


async def fail(
    session: AsyncSession,
    job: Job,
    worker_id: str,
    error: str,
    *,
    retryable: bool,
    backoff: BackoffPolicy | None = None,
) -> JobStatus:
    """Record a failure: requeue with backoff if allowed, otherwise fail permanently."""
    policy = backoff or BackoffPolicy()
    if retryable and job.attempts < job.max_attempts:
        await _owned_update(
            session,
            job.id,
            worker_id,
            status=JobStatus.QUEUED,
            run_after=func.now() + policy.delay(job.attempts),
            locked_by=None,
            locked_until=None,
            last_error=error,
        )
        return JobStatus.QUEUED
    await _owned_update(
        session,
        job.id,
        worker_id,
        status=JobStatus.FAILED,
        locked_by=None,
        locked_until=None,
        last_error=error,
    )
    return JobStatus.FAILED


async def reap_expired(session: AsyncSession) -> int:
    """Return jobs whose worker vanished (lease expired) to the queue, or fail exhausted ones."""
    expired = (Job.status == JobStatus.RUNNING) & (Job.locked_until < func.now())
    requeued = await session.execute(
        update(Job)
        .where(expired, Job.attempts < Job.max_attempts)
        .values(
            status=JobStatus.QUEUED, locked_by=None, locked_until=None, last_error="lease expired"
        )
    )
    failed = await session.execute(
        update(Job)
        .where(expired, Job.attempts >= Job.max_attempts)
        .values(
            status=JobStatus.FAILED,
            locked_by=None,
            locked_until=None,
            last_error="lease expired; attempts exhausted",
        )
    )
    return int(requeued.rowcount + failed.rowcount)  # type: ignore[attr-defined]


async def _owned_update(session: AsyncSession, job_id: UUID, worker_id: str, **values: Any) -> None:
    result = await session.execute(
        update(Job)
        .where(Job.id == job_id, Job.locked_by == worker_id, Job.status == JobStatus.RUNNING)
        .values(**values)
    )
    if result.rowcount == 0:  # type: ignore[attr-defined]
        raise LeaseLostError(f"Worker {worker_id} no longer owns job {job_id}")
