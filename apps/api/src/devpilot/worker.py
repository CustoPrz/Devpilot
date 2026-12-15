"""Worker process: claims jobs from Postgres and dispatches them to handlers by kind."""

import asyncio
import logging
import os
import socket
from collections.abc import Awaitable, Callable
from datetime import timedelta

from devpilot.actions.executor import handle_execute_action
from devpilot.actions.service import EXECUTE_JOB
from devpilot.config import get_settings
from devpilot.db import make_engine, make_sessionmaker
from devpilot.jobs import queue
from devpilot.jobs.models import Job
from devpilot.runs.handler import JOB_KIND, handle_code_review
from devpilot.runtime import WorkerContext

log = logging.getLogger("devpilot.worker")

Handler = Callable[[Job, WorkerContext], Awaitable[None]]
HANDLERS: dict[str, Handler] = {
    JOB_KIND: handle_code_review,
    EXECUTE_JOB: handle_execute_action,
}


class PermanentJobError(Exception):
    """Raised by a handler when retrying cannot help (bad input, policy violation)."""


async def run_once(ctx: WorkerContext, worker_id: str, lease: timedelta) -> bool:
    """Claim and process at most one job. Returns True if a job was processed."""
    async with ctx.sessions.begin() as s:
        await queue.reap_expired(s)
        job = await queue.claim(s, worker_id, lease, kinds=list(HANDLERS))
    if job is None:
        return False

    handler = HANDLERS[job.kind]
    try:
        await handler(job, ctx)
    except PermanentJobError as exc:
        async with ctx.sessions.begin() as s:
            await queue.fail(s, job, worker_id, str(exc), retryable=False)
    except Exception as exc:
        log.exception("job %s failed", job.id)
        async with ctx.sessions.begin() as s:
            await queue.fail(s, job, worker_id, f"{type(exc).__name__}: {exc}", retryable=True)
    else:
        async with ctx.sessions.begin() as s:
            await queue.complete(s, job.id, worker_id)
    return True


async def serve() -> None:
    settings = get_settings()
    engine = make_engine(str(settings.database_url))
    ctx = WorkerContext.build(make_sessionmaker(engine), settings)
    worker_id = f"{socket.gethostname()}:{os.getpid()}"
    lease = timedelta(seconds=settings.job_lease_seconds)
    log.info("worker %s started (providers: %s)", worker_id, ", ".join(ctx.providers))
    try:
        while True:
            if not await run_once(ctx, worker_id, lease):
                await asyncio.sleep(settings.job_poll_interval_seconds)
    finally:
        await engine.dispose()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(serve())
