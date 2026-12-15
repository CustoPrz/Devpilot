"""Runs: create, list, inspect, follow live, cancel."""

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from devpilot.api.deps import (
    get_github,
    get_providers,
    get_sessions,
    get_source,
    get_workspace_id,
)
from devpilot.api.github import require_installation
from devpilot.api.schemas import (
    CreateRunRequest,
    FindingOut,
    PullRequestRef,
    RunDetail,
    RunSummary,
    Step,
    StepUsage,
)
from devpilot.github.client import GitHubError, GitHubNotFoundError
from devpilot.jobs import queue
from devpilot.reviews.models import Finding
from devpilot.runs import service
from devpilot.runs.domain import TERMINAL, InvalidTransitionError, cancel_target
from devpilot.runs.handler import AGENT_NAME, JOB_KIND
from devpilot.runs.models import Run, RunEvent
from devpilot.runtime import ProviderEntry
from devpilot.sources.fixture import FixtureSource
from devpilot.sources.models import ChangedFile

router = APIRouter(prefix="/api/runs", tags=["runs"])
Sessions = Annotated[async_sessionmaker[AsyncSession], Depends(get_sessions)]

SSE_POLL_SECONDS = 0.4
SSE_KEEPALIVE_SECONDS = 15.0


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_run(
    body: CreateRunRequest,
    request: Request,
    sessions: Sessions,
    source: Annotated[FixtureSource, Depends(get_source)],
    providers: Annotated[dict[str, ProviderEntry], Depends(get_providers)],
    workspace_id: Annotated[UUID, Depends(get_workspace_id)],
) -> RunSummary:
    entry = providers.get(body.provider)
    if entry is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Provider not enabled.")

    run_input: dict[str, Any]
    if body.source == "fixture":
        meta = next((m for m in source.list() if m.id == body.pr_id), None)
        if meta is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown pull request.")
        run_input = {"source": "fixture", "pr_id": meta.id}
    else:
        assert body.installation_id is not None
        assert body.repo is not None
        assert body.number is not None
        github = get_github(request)
        await require_installation(sessions, workspace_id, body.installation_id)
        try:
            # Reading the pull request now proves this installation can see it, and gives the
            # run a title before the worker picks it up.
            meta = await github.pull(body.installation_id, body.repo, body.number)
        except ValueError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
        except GitHubNotFoundError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Pull request not found.") from exc
        except GitHubError as exc:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
        run_input = {
            "source": "github",
            "installation_id": body.installation_id,
            "repo": meta.repo,
            "number": meta.number,
        }

    async with sessions.begin() as s:
        run = Run(
            workspace_id=workspace_id,
            agent=AGENT_NAME,
            input={**run_input, "pr": meta.model_dump(), "provider": entry.id},
            # Known at creation, so a queued run already says who will review it.
            provider=entry.provider.name,
            model=entry.agent_config.model,
        )
        s.add(run)
        await s.flush()
        await service.append_event(s, run.id, "created", {"pr": meta.id})
        # Transactional enqueue: the run and its job exist together or not at all.
        await queue.enqueue(s, JOB_KIND, {"run_id": str(run.id)}, idempotency_key=f"run:{run.id}")
    return _summary(run, 0, 0)


@router.get("")
async def list_runs(
    sessions: Sessions, workspace_id: Annotated[UUID, Depends(get_workspace_id)]
) -> list[RunSummary]:
    async with sessions() as s:
        runs = (
            (
                await s.execute(
                    select(Run)
                    .where(Run.workspace_id == workspace_id, Run.eval_run_id.is_(None))
                    .order_by(Run.created_at.desc())
                    .limit(100)
                )
            )
            .scalars()
            .all()
        )
        counts = await _finding_counts(s, [r.id for r in runs])
    return [_summary(r, *counts.get(r.id, (0, 0))) for r in runs]


@router.get("/{run_id}")
async def get_run(
    run_id: UUID, sessions: Sessions, workspace_id: Annotated[UUID, Depends(get_workspace_id)]
) -> RunDetail:
    async with sessions() as s:
        run = await _get_owned(s, run_id, workspace_id)
        events = (
            (
                await s.execute(
                    select(RunEvent).where(RunEvent.run_id == run_id).order_by(RunEvent.seq)
                )
            )
            .scalars()
            .all()
        )
        findings = (
            (
                await s.execute(
                    select(Finding).where(Finding.run_id == run_id).order_by(Finding.ordinal)
                )
            )
            .scalars()
            .all()
        )
    steps, attempts = _steps(events, run.started_at)
    kept = sum(1 for f in findings if f.status == "kept")
    summary = _summary(run, kept, len(findings) - kept)
    files = [ChangedFile.model_validate(f) for f in (run.snapshot or {}).get("files", [])]
    return RunDetail(
        **summary.model_dump(),
        summary=run.summary,
        input_tokens=run.input_tokens,
        output_tokens=run.output_tokens,
        usage_estimated=run.usage_estimated,
        attempts=attempts,
        last_event_seq=run.last_event_seq,
        steps=steps,
        files=files,
        findings=[FindingOut.model_validate(f, from_attributes=True) for f in findings],
    )


@router.post("/{run_id}/cancel")
async def cancel_run(
    run_id: UUID, sessions: Sessions, workspace_id: Annotated[UUID, Depends(get_workspace_id)]
) -> RunSummary:
    try:
        async with sessions.begin() as s:
            run = await _get_owned(s, run_id, workspace_id)
            await service.transition(s, run_id, run.status, cancel_target(run.status))
    except (InvalidTransitionError, service.ConcurrentUpdateError) as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This run can no longer be cancelled."
        ) from exc
    async with sessions() as s:
        run = await _get_owned(s, run_id, workspace_id)
    return _summary(run, 0, 0)


@router.get("/{run_id}/events", response_class=StreamingResponse)
async def stream_events(
    run_id: UUID,
    request: Request,
    sessions: Sessions,
    workspace_id: Annotated[UUID, Depends(get_workspace_id)],
    last_event_id: Annotated[str | None, Header()] = None,
) -> StreamingResponse:
    """Server-Sent Events. Resumable: the browser resends Last-Event-ID after a reconnect.

    Polls the event table; LISTEN/NOTIFY can replace polling without changing the contract.
    """
    async with sessions() as s:
        await _get_owned(s, run_id, workspace_id)
    start = int(last_event_id) if last_event_id and last_event_id.isdigit() else 0
    return StreamingResponse(
        _event_stream(sessions, run_id, start, request),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _event_stream(
    sessions: async_sessionmaker[AsyncSession], run_id: UUID, last: int, request: Request
) -> AsyncIterator[str]:
    idle = 0.0
    yield "retry: 2000\n\n"
    while not await request.is_disconnected():
        async with sessions() as s:
            events = (
                (
                    await s.execute(
                        select(RunEvent)
                        .where(RunEvent.run_id == run_id, RunEvent.seq > last)
                        .order_by(RunEvent.seq)
                        .limit(200)
                    )
                )
                .scalars()
                .all()
            )
            run_status = (await s.execute(select(Run.status).where(Run.id == run_id))).scalar_one()
        for e in events:
            data = json.dumps({"seq": e.seq, "type": e.type, "payload": e.payload})
            yield f"id: {e.seq}\nevent: run_event\ndata: {data}\n\n"
            last = e.seq
        if not events and run_status in TERMINAL:
            yield "event: end\ndata: {}\n\n"
            return
        if events:
            idle = 0.0
        else:
            idle += SSE_POLL_SECONDS
            if idle >= SSE_KEEPALIVE_SECONDS:
                idle = 0.0
                yield ": keepalive\n\n"
        await asyncio.sleep(SSE_POLL_SECONDS)


async def _get_owned(s: AsyncSession, run_id: UUID, workspace_id: UUID) -> Run:
    run = await s.get(Run, run_id)
    # Same response for "missing" and "other workspace": never confirm another tenant's ids.
    if run is None or run.workspace_id != workspace_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Run not found.")
    return run


async def _finding_counts(s: AsyncSession, run_ids: list[UUID]) -> dict[UUID, tuple[int, int]]:
    if not run_ids:
        return {}
    rows = await s.execute(
        select(Finding.run_id, Finding.status, func.count())
        .where(Finding.run_id.in_(run_ids))
        .group_by(Finding.run_id, Finding.status)
    )
    counts: dict[UUID, list[int]] = {}
    for run_id, st, n in rows:
        counts.setdefault(run_id, [0, 0])[0 if st == "kept" else 1] += n
    return {k: (v[0], v[1]) for k, v in counts.items()}


def _summary(run: Run, kept: int, dropped: int) -> RunSummary:
    pr = run.input.get("pr", {})
    duration = None
    if run.started_at and run.finished_at:
        duration = round((run.finished_at - run.started_at).total_seconds() * 1000)
    return RunSummary(
        id=run.id,
        status=run.status,
        agent=run.agent,
        source=run.input.get("source", "fixture"),
        pr=PullRequestRef.model_validate(pr),
        provider=run.provider,
        model=run.model,
        agent_version=run.agent_version,
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
        duration_ms=duration,
        findings_kept=kept,
        findings_dropped=dropped,
        error=run.error,
        recorded=bool(run.input.get("recorded")),
    )


def _steps(events: Any, started_at: datetime | None) -> tuple[list[Step], int]:
    """Fold step events into steps, keeping only the latest attempt."""
    started: dict[str, tuple[Any, Any]] = {}
    finished: dict[str, Any] = {}
    attempts = 0
    for e in events:
        if e.type == "step_started":
            started[e.payload["step"]] = (e.payload, e.created_at)
            attempts = max(attempts, int(e.payload["attempt"]))
        elif e.type == "step_finished":
            finished[e.payload["step"]] = e.payload
    steps: list[Step] = []
    for step_id, (p, at) in started.items():
        if int(p["attempt"]) != attempts:
            continue
        done = finished.get(step_id)
        usage = done.get("usage") if done else None
        error = done.get("error") if done else None
        steps.append(
            Step(
                id=step_id,
                attempt=int(p["attempt"]),
                kind=p["kind"],
                name=p["name"],
                state="running" if done is None else "failed" if error else "done",
                input=p.get("input") or {},
                output=(done or {}).get("output") or {},
                usage=StepUsage.model_validate(usage) if usage else None,
                error=error,
                offset_ms=round((at - started_at).total_seconds() * 1000) if started_at else 0,
                duration_ms=done.get("duration_ms") if done else None,
            )
        )
    return steps, attempts
