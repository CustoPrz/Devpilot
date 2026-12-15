"""Abuse limits for the public demo: write rate limits, a cap on queued work, and pruning.

In-memory limits are enough here: the demo runs as a single process (docs/deployment.md).
"""

import time
from collections import deque
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from devpilot.evals.models import EvalRun
from devpilot.jobs.models import Job, JobStatus
from devpilot.runs.models import Run

WINDOW_SECONDS = 3600.0


def client_ip(forwarded_for: str | None, peer: str | None) -> str:
    """The client address as seen by our one trusted proxy.

    The hosting proxy appends the address it saw to X-Forwarded-For, so the last entry is the
    only one a client cannot forge. Taking the first entry would let anyone pick their own
    rate-limit key, which is the exact defect seeded in the payments-api-87 eval case.
    """
    if forwarded_for:
        last = forwarded_for.split(",")[-1].strip()
        if last:
            return last
    return peer or "unknown"


class WriteLimiter:
    """Sliding one-hour window, per client and in total."""

    def __init__(self, per_client: int, total: int) -> None:
        self.per_client = per_client
        self.total = total
        self._clients: dict[str, deque[float]] = {}
        self._all: deque[float] = deque()

    def allow(self, client: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        horizon = now - WINDOW_SECONDS
        while self._all and self._all[0] <= horizon:
            self._all.popleft()
        hits = self._clients.setdefault(client, deque())
        while hits and hits[0] <= horizon:
            hits.popleft()
        if len(hits) >= self.per_client or len(self._all) >= self.total:
            return False
        hits.append(now)
        self._all.append(now)
        # Forget idle clients so the map cannot grow without bound.
        if len(self._clients) > 10_000:
            self._clients = {k: v for k, v in self._clients.items() if v}
        return True


async def open_jobs(sessions: async_sessionmaker[AsyncSession]) -> int:
    async with sessions() as s:
        n = await s.scalar(
            select(func.count())
            .select_from(Job)
            .where(Job.status.in_([JobStatus.QUEUED, JobStatus.RUNNING]))
        )
    return int(n or 0)


async def prune_visitor_data(
    sessions: async_sessionmaker[AsyncSession], older_than: timedelta
) -> int:
    """Delete runs and evaluations visitors created, once they are older than the retention
    window. Recorded runs are kept. Findings, events and proposals go with their run."""
    cutoff = func.now() - older_than
    async with sessions.begin() as s:
        evals = await s.execute(
            delete(EvalRun)
            .where(EvalRun.created_at < cutoff, EvalRun.provider.not_in(["ollama"]))
            .returning(EvalRun.id)
        )
        runs = await s.execute(
            delete(Run)
            .where(Run.created_at < cutoff, Run.input["recorded"].astext.is_(None))
            .returning(Run.id)
        )
        return len(evals.all()) + len(runs.all())
