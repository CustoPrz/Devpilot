"""Job handler that executes a code review run end to end.

Idempotency under at-least-once delivery:
- A run already in a terminal state is left untouched (duplicate delivery).
- A run found RUNNING belongs to a previous attempt that died; it is restarted explicitly and
  the restart is recorded in the event log.
- Findings, totals and the final status are written in one transaction, so a crash can never
  leave a "succeeded" run without findings or findings without a finished run.
"""

import logging
from uuid import UUID

from sqlalchemy import select

from devpilot.agents.code_review.agent import AGENT_NAME, AgentError, agent_version, run_review
from devpilot.agents.code_review.validate import validate_findings
from devpilot.agents.recorder import RunCancelledError
from devpilot.jobs.models import Job
from devpilot.llm.types import ProviderError
from devpilot.reviews.models import Finding
from devpilot.runs import service
from devpilot.runs.domain import TERMINAL, RunStatus
from devpilot.runs.models import Run
from devpilot.runs.recorder import DbRecorder
from devpilot.runtime import DEFAULT_PROVIDER, WorkerContext
from devpilot.sources.fixture import UnknownPullRequestError

log = logging.getLogger("devpilot.runs")
JOB_KIND = "code_review"


async def handle_code_review(job: Job, ctx: WorkerContext) -> None:
    run_id = UUID(job.payload["run_id"])
    if not await _start(ctx, run_id):
        return
    recorder = DbRecorder(ctx.sessions, run_id, attempt=job.attempts)
    try:
        await _execute(ctx, run_id, recorder)
    except RunCancelledError:
        async with ctx.sessions.begin() as s:
            await service.transition(s, run_id, RunStatus.CANCELLING, RunStatus.CANCELLED)
    except AgentError as exc:
        await _finish_failed(ctx, run_id, str(exc))
    except Exception as exc:
        if job.attempts < job.max_attempts:
            raise  # transient: the queue retries, and the next attempt restarts the run
        log.exception("run %s failed on its last attempt", run_id)
        message = (
            str(exc)
            if isinstance(exc, ProviderError)
            else (f"Unexpected error: {type(exc).__name__}")
        )
        await _finish_failed(ctx, run_id, message)


async def _start(ctx: WorkerContext, run_id: UUID) -> bool:
    async with ctx.sessions.begin() as s:
        run = (await s.execute(select(Run).where(Run.id == run_id).with_for_update())).scalar_one()
        if run.status in TERMINAL:
            return False
        if run.status is RunStatus.CANCELLING:
            await service.transition(s, run_id, RunStatus.CANCELLING, RunStatus.CANCELLED)
            return False
        if run.status is RunStatus.RUNNING:
            await service.append_event(s, run_id, "attempt_restarted", {})
            await service.transition(s, run_id, RunStatus.RUNNING, RunStatus.QUEUED)
        await service.transition(s, run_id, RunStatus.QUEUED, RunStatus.RUNNING)
    return True


async def _execute(ctx: WorkerContext, run_id: UUID, recorder: DbRecorder) -> None:
    async with ctx.sessions() as s:
        run_input = (await s.execute(select(Run.input).where(Run.id == run_id))).scalar_one()
    pr_id = run_input["pr_id"]
    entry = ctx.providers.get(run_input.get("provider", DEFAULT_PROVIDER))
    if entry is None:
        raise AgentError("The provider chosen for this run is not enabled on this worker.")

    async with recorder.step(
        "system", "Snapshot pull request", {"source": "fixture", "pr": pr_id}
    ) as st:
        try:
            snapshot = ctx.source.snapshot(pr_id)
        except UnknownPullRequestError as exc:
            raise AgentError(f"Pull request {pr_id!r} not found in the fixture source.") from exc
        excluded = [f.path for f in snapshot.files if f.excluded]
        st.output = {
            "head_sha": snapshot.pr.head_sha,
            "files": len(snapshot.files),
            "hunks": sum(len(f.hunks) for f in snapshot.files),
            "excluded": excluded,
        }
    async with ctx.sessions.begin() as s:
        run = await s.get(Run, run_id)
        assert run is not None
        run.snapshot = snapshot.model_dump(exclude={"head_contents"})
        run.agent_version = agent_version(entry.agent_config)
        run.provider = entry.provider.name
        run.model = entry.agent_config.model

    outcome = await run_review(snapshot, entry.provider, recorder, entry.agent_config)

    async with recorder.step(
        "system", "Validate line references", {"findings": len(outcome.submission.findings)}
    ) as st:
        kept, dropped = validate_findings(snapshot, outcome.submission.findings)
        st.output = {
            "kept": len(kept),
            "dropped": len(dropped),
            "reasons": [
                {"file": d.finding.file, "line": d.finding.line, "reason": d.reason.value}
                for d in dropped
            ],
        }

    async with ctx.sessions.begin() as s:
        # Lock the run: a cancel request arriving now waits for us, or we see it and honour it.
        run = (await s.execute(select(Run).where(Run.id == run_id).with_for_update())).scalar_one()
        if run.status is RunStatus.CANCELLING:
            await service.transition(s, run_id, RunStatus.CANCELLING, RunStatus.CANCELLED)
            return
        dropped_by_id = {id(d.finding): d.reason for d in dropped}
        for i, f in enumerate(outcome.submission.findings):
            reason = dropped_by_id.get(id(f))
            s.add(
                Finding(
                    run_id=run_id,
                    ordinal=i,
                    status="dropped" if reason else "kept",
                    drop_reason=reason.value if reason else None,
                    file=f.file,
                    line=f.line,
                    severity=f.severity,
                    confidence=f.confidence,
                    title=f.title,
                    body=f.body,
                )
            )
        run.summary = outcome.submission.summary
        run.input_tokens = outcome.usage.input_tokens
        run.output_tokens = outcome.usage.output_tokens
        run.usage_estimated = outcome.usage.estimated
        await service.transition(s, run_id, RunStatus.RUNNING, RunStatus.SUCCEEDED)


async def _finish_failed(ctx: WorkerContext, run_id: UUID, error: str) -> None:
    async with ctx.sessions.begin() as s:
        status = (await s.execute(select(Run.status).where(Run.id == run_id))).scalar_one()
        if status is RunStatus.CANCELLING:
            await service.transition(s, run_id, status, RunStatus.CANCELLED)
        elif status is RunStatus.RUNNING:
            await service.transition(s, run_id, status, RunStatus.FAILED, error=error)


__all__ = ["AGENT_NAME", "JOB_KIND", "handle_code_review"]
