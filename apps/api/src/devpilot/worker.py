"""Worker process: claims jobs from Postgres and dispatches them to handlers.

Handlers are registered per job kind. The first real one (code review runs) arrives with Slice 1.
"""

import asyncio
import logging
import os
import socket
from collections.abc import Awaitable, Callable
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from devpilot.config import get_settings
from devpilot.db import make_engine, make_sessionmaker
from devpilot.jobs import queue
from devpilot.jobs.models import Job

log = logging.getLogger("devpilot.worker")

Handler = Callable[[Job], Awaitable[None]]
HANDLERS: dict[str, Handler] = {}


class PermanentJobError(Exception):
    """Raised by a handler when retrying cannot help (bad input, policy violation)."""


async def run_once(
    sessions: async_sessionmaker[AsyncSession], worker_id: str, lease: timedelta
) -> bool:
    """Claim and process at most one job. Returns True if a job was processed."""
    async with sessions.begin() as s:
        await queue.reap_expired(s)
        job = await queue.claim(s, worker_id, lease, kinds=list(HANDLERS) or None)
    if job is None:
        return False

    handler = HANDLERS.get(job.kind)
    try:
        if handler is None:
            raise PermanentJobError(f"No handler for job kind {job.kind!r}")
        await handler(job)
    except PermanentJobError as exc:
        async with sessions.begin() as s:
            await queue.fail(s, job, worker_id, str(exc), retryable=False)
    except Exception as exc:
        log.exception("job %s failed", job.id)
        async with sessions.begin() as s:
            await queue.fail(s, job, worker_id, f"{type(exc).__name__}: {exc}", retryable=True)
    else:
        async with sessions.begin() as s:
            await queue.complete(s, job.id, worker_id)
    return True


async def serve() -> None:
    settings = get_settings()
    engine = make_engine(str(settings.database_url))
    sessions = make_sessionmaker(engine)
    worker_id = f"{socket.gethostname()}:{os.getpid()}"
    lease = timedelta(seconds=settings.job_lease_seconds)
    log.info("worker %s started", worker_id)
    try:
        while True:
            if not await run_once(sessions, worker_id, lease):
                await asyncio.sleep(settings.job_poll_interval_seconds)
    finally:
        await engine.dispose()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(serve())
