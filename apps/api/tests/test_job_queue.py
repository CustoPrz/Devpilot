"""Integration tests for the Postgres job queue, against a real database."""

import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from devpilot.jobs import queue
from devpilot.jobs.models import Job, JobStatus

LEASE = timedelta(seconds=30)
NO_JITTER = queue.BackoffPolicy(base_seconds=5, cap_seconds=60, rand=lambda: 0.0)

Sessions = async_sessionmaker[AsyncSession]


async def _enqueue(sessions: Sessions, n: int = 1, **kw: object) -> list[str]:
    async with sessions.begin() as s:
        return [str(await queue.enqueue(s, "test", {"i": i}, **kw)) for i in range(n)]  # type: ignore[arg-type]


async def _get(sessions: Sessions, job_id: object) -> Job:
    async with sessions() as s:
        return (await s.execute(select(Job).where(Job.id == job_id))).scalar_one()


async def _expire_leases(sessions: Sessions) -> None:
    async with sessions.begin() as s:
        await s.execute(text("UPDATE jobs SET locked_until = now() - interval '1 second'"))


async def _make_runnable(sessions: Sessions) -> None:
    async with sessions.begin() as s:
        await s.execute(text("UPDATE jobs SET run_after = now() - interval '1 second'"))


async def test_concurrent_workers_never_claim_the_same_job(sessions: Sessions) -> None:
    await _enqueue(sessions, n=20)

    async def worker(name: str) -> list[str]:
        claimed: list[str] = []
        while True:
            async with sessions.begin() as s:
                job = await queue.claim(s, name, LEASE)
                if job is None:
                    return claimed
                claimed.append(str(job.id))
                await asyncio.sleep(0)  # yield while holding the row lock

    results = await asyncio.gather(*(worker(f"w{i}") for i in range(5)))
    all_claimed = [j for r in results for j in r]
    assert len(all_claimed) == 20
    assert len(set(all_claimed)) == 20, "a job was claimed by two workers"


async def test_claim_skips_jobs_scheduled_in_the_future(sessions: Sessions) -> None:
    [job_id] = await _enqueue(sessions)
    async with sessions.begin() as s:
        await s.execute(text("UPDATE jobs SET run_after = now() + interval '1 hour'"))
    async with sessions.begin() as s:
        assert await queue.claim(s, "w", LEASE) is None
    assert (await _get(sessions, job_id)).status is JobStatus.QUEUED


async def test_enqueue_with_same_idempotency_key_returns_the_original_job(
    sessions: Sessions,
) -> None:
    async with sessions.begin() as s:
        first = await queue.enqueue(s, "review", {"pr": 87}, idempotency_key="run:42")
    async with sessions.begin() as s:
        second = await queue.enqueue(s, "review", {"pr": 87}, idempotency_key="run:42")
    async with sessions() as s:
        count = (await s.execute(text("SELECT count(*) FROM jobs"))).scalar_one()
    assert first == second
    assert count == 1


async def test_retryable_failure_requeues_with_exponential_backoff(sessions: Sessions) -> None:
    [job_id] = await _enqueue(sessions, max_attempts=3)
    delays = []
    for _attempt in (1, 2):
        async with sessions.begin() as s:
            job = await queue.claim(s, "w", LEASE)
            assert job is not None
            status = await queue.fail(s, job, "w", "boom", retryable=True, backoff=NO_JITTER)
            assert status is JobStatus.QUEUED
            delay = (await s.execute(text("SELECT run_after - now() FROM jobs"))).scalar_one()
            delays.append(round(delay.total_seconds()))
        await _make_runnable(sessions)
    assert delays == [5, 10]
    job = await _get(sessions, job_id)
    assert job.attempts == 2
    assert job.last_error == "boom"


async def test_job_fails_permanently_after_max_attempts(sessions: Sessions) -> None:
    [job_id] = await _enqueue(sessions, max_attempts=2)
    for expected in (JobStatus.QUEUED, JobStatus.FAILED):
        async with sessions.begin() as s:
            job = await queue.claim(s, "w", LEASE)
            assert job is not None
            assert (
                await queue.fail(s, job, "w", "boom", retryable=True, backoff=NO_JITTER) is expected
            )
        await _make_runnable(sessions)
    assert (await _get(sessions, job_id)).status is JobStatus.FAILED


async def test_non_retryable_failure_is_final_on_first_attempt(sessions: Sessions) -> None:
    [job_id] = await _enqueue(sessions, max_attempts=5)
    async with sessions.begin() as s:
        job = await queue.claim(s, "w", LEASE)
        assert job is not None
        await queue.fail(s, job, "w", "invalid input", retryable=False)
    assert (await _get(sessions, job_id)).status is JobStatus.FAILED


async def test_expired_lease_is_reclaimed_and_old_worker_is_fenced_out(sessions: Sessions) -> None:
    [job_id] = await _enqueue(sessions)
    async with sessions.begin() as s:
        job = await queue.claim(s, "slow-worker", LEASE)
        assert job is not None

    await _expire_leases(sessions)  # slow-worker stalls past its lease
    async with sessions.begin() as s:
        assert await queue.reap_expired(s) == 1
        new = await queue.claim(s, "fast-worker", LEASE)
        assert new is not None
        assert str(new.id) == job_id

    # The stalled worker wakes up and tries to finish: it must not be able to.
    async with sessions.begin() as s:
        with pytest.raises(queue.LeaseLostError):
            await queue.complete(s, job.id, "slow-worker")

    async with sessions.begin() as s:
        await queue.complete(s, job.id, "fast-worker")
    assert (await _get(sessions, job_id)).status is JobStatus.DONE


async def test_reaper_fails_expired_jobs_with_no_attempts_left(sessions: Sessions) -> None:
    [job_id] = await _enqueue(sessions, max_attempts=1)
    async with sessions.begin() as s:
        assert await queue.claim(s, "w", LEASE) is not None
    await _expire_leases(sessions)
    async with sessions.begin() as s:
        await queue.reap_expired(s)
    job = await _get(sessions, job_id)
    assert job.status is JobStatus.FAILED
    assert job.last_error is not None
    assert "exhausted" in job.last_error


async def test_heartbeat_extends_the_lease(sessions: Sessions) -> None:
    await _enqueue(sessions)
    async with sessions.begin() as s:
        job = await queue.claim(s, "w", timedelta(seconds=1))
        assert job is not None
    async with sessions.begin() as s:
        await queue.heartbeat(s, job.id, "w", timedelta(minutes=10))
        remaining = (await s.execute(text("SELECT locked_until - now() FROM jobs"))).scalar_one()
    assert remaining > timedelta(minutes=9)


def test_backoff_is_capped() -> None:
    assert NO_JITTER.delay(1) == timedelta(seconds=5)
    assert NO_JITTER.delay(4) == timedelta(seconds=40)
    assert NO_JITTER.delay(10) == timedelta(seconds=60)
