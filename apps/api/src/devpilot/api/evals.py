"""Eval Lab: run the review agent over a suite of cases with an answer key, score it in code.

An evaluation is a batch of ordinary review runs (one per case), so every case is observable in
the Run Inspector. Scores are computed on read from the frozen answer key and the stored
findings: there is no scoring job to retry, and a result can always be recomputed (ADR-0012).
"""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from devpilot.agents.code_review.agent import agent_version
from devpilot.api.deps import (
    Principal,
    get_principal,
    get_providers,
    get_sessions,
    get_settings_dep,
    get_source,
)
from devpilot.api.schemas import (
    CreateEvalRequest,
    EvalCaseOut,
    EvalCaseResult,
    EvalDetail,
    EvalFindingRef,
    EvalIssueResult,
    EvalSummary,
    EvalTotals,
    ExpectedIssueOut,
    SuiteOut,
)
from devpilot.evals.cases import SUITE, EvalCase, load_suite
from devpilot.evals.models import EvalRun
from devpilot.evals.score import Located, score_case
from devpilot.jobs import queue
from devpilot.reviews.models import Finding
from devpilot.runs import service
from devpilot.runs.domain import TERMINAL, RunStatus
from devpilot.runs.handler import AGENT_NAME, JOB_KIND
from devpilot.runs.models import Run
from devpilot.runtime import ProviderEntry
from devpilot.sources.fixture import FixtureSource

router = APIRouter(prefix="/api/evals", tags=["evals"])
Sessions = Annotated[async_sessionmaker[AsyncSession], Depends(get_sessions)]
Caller = Annotated[Principal, Depends(get_principal)]


def _suite(request: Request) -> list[EvalCase]:
    return load_suite(get_settings_dep(request).evals_dir)


def _case_out(case: EvalCase) -> EvalCaseOut:
    return EvalCaseOut(
        id=case.id,
        pr_id=case.pr_id,
        title=case.title,
        expected=[ExpectedIssueOut.model_validate(i.model_dump()) for i in case.expected],
        acceptable=[ExpectedIssueOut.model_validate(i.model_dump()) for i in case.acceptable],
    )


@router.get("/suite")
async def get_suite(request: Request, _: Caller) -> SuiteOut:
    return SuiteOut(suite=SUITE, cases=[_case_out(c) for c in _suite(request)])


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_eval(
    body: CreateEvalRequest,
    request: Request,
    sessions: Sessions,
    caller: Caller,
    source: Annotated[FixtureSource, Depends(get_source)],
    providers: Annotated[dict[str, ProviderEntry], Depends(get_providers)],
) -> EvalSummary:
    entry = providers.get(body.provider)
    if entry is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "provider_not_enabled")
    cases = _suite(request)
    metas = {m.id: m for m in source.list()}
    if not cases or any(c.pr_id not in metas for c in cases):
        raise HTTPException(status.HTTP_409_CONFLICT, "suite_invalid")

    async with sessions.begin() as s:
        ev = EvalRun(
            workspace_id=caller.workspace_id,
            created_by=caller.user.id if caller.user else None,
            suite=SUITE,
            provider=entry.id,
            model=entry.agent_config.model,
            agent_version=agent_version(entry.agent_config),
            cases=[c.model_dump(mode="json") for c in cases],
        )
        s.add(ev)
        await s.flush()
        for case in cases:
            meta = metas[case.pr_id]
            run = Run(
                workspace_id=caller.workspace_id,
                agent=AGENT_NAME,
                eval_run_id=ev.id,
                input={
                    "source": "fixture",
                    "pr_id": meta.id,
                    "pr": meta.model_dump(),
                    "provider": entry.id,
                    "eval_case": case.id,
                },
                provider=entry.provider.name,
                model=entry.agent_config.model,
            )
            s.add(run)
            await s.flush()
            await service.append_event(s, run.id, "created", {"pr": meta.id, "eval": str(ev.id)})
            # Same transaction: the evaluation, its runs and their jobs exist together or not.
            await queue.enqueue(
                s, JOB_KIND, {"run_id": str(run.id)}, idempotency_key=f"run:{run.id}"
            )
        detail = await _detail(s, ev)
    return EvalSummary.model_validate(detail.model_dump(exclude={"cases"}))


@router.get("")
async def list_evals(sessions: Sessions, caller: Caller) -> list[EvalSummary]:
    async with sessions() as s:
        evs = (
            (
                await s.execute(
                    select(EvalRun)
                    .where(EvalRun.workspace_id == caller.workspace_id)
                    .order_by(EvalRun.created_at.desc())
                    .limit(50)
                )
            )
            .scalars()
            .all()
        )
        details = [await _detail(s, ev) for ev in evs]
    return [EvalSummary.model_validate(d.model_dump(exclude={"cases"})) for d in details]


@router.get("/{eval_id}")
async def get_eval(eval_id: UUID, sessions: Sessions, caller: Caller) -> EvalDetail:
    async with sessions() as s:
        ev = await s.get(EvalRun, eval_id)
        # Same answer for "missing" and "another workspace's".
        if ev is None or ev.workspace_id != caller.workspace_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Evaluation not found.")
        return await _detail(s, ev)


async def _detail(s: AsyncSession, ev: EvalRun) -> EvalDetail:
    runs = (await s.execute(select(Run).where(Run.eval_run_id == ev.id))).scalars().all()
    by_case = {str(r.input.get("eval_case")): r for r in runs}
    findings = (
        (
            await s.execute(
                select(Finding)
                .where(Finding.run_id.in_([r.id for r in runs]))
                .order_by(Finding.run_id, Finding.ordinal)
            )
        )
        .scalars()
        .all()
        if runs
        else []
    )
    per_run: dict[UUID, list[Finding]] = {}
    for f in findings:
        per_run.setdefault(f.run_id, []).append(f)

    results: list[EvalCaseResult] = []
    for raw in ev.cases:
        case = EvalCase.model_validate(raw)
        run = by_case.get(case.id)
        if run is None:  # cannot happen for rows created by create_eval; skip defensively
            continue
        results.append(_case_result(case, run, per_run.get(run.id, [])))
    return EvalDetail(
        id=ev.id,
        suite=ev.suite,
        status="finished" if all(r.status in TERMINAL for r in runs) else "running",
        provider=ev.provider,
        model=ev.model,
        agent_version=ev.agent_version,
        created_at=ev.created_at,
        totals=_totals(results, runs),
        recorded=bool(runs) and all(r.input.get("recorded") for r in runs),
        cases=results,
    )


def _ref(f: Finding) -> EvalFindingRef:
    return EvalFindingRef(title=f.title, file=f.file, line=f.line)


def _case_result(case: EvalCase, run: Run, findings: list[Finding]) -> EvalCaseResult:
    kept = [f for f in findings if f.status == "kept"]
    by_ordinal = {f.ordinal: f for f in kept}
    # Only a succeeded run is scored; a failed or unfinished one finds nothing.
    scored = run.status is RunStatus.SUCCEEDED
    score = score_case(case, [Located(f.ordinal, f.file, f.line) for f in kept] if scored else [])

    def issue(i: Any, ordinal: int | None) -> EvalIssueResult:
        return EvalIssueResult(
            issue=ExpectedIssueOut.model_validate(i.model_dump()),
            finding=_ref(by_ordinal[ordinal]) if ordinal is not None else None,
        )

    duration = None
    if run.started_at and run.finished_at:
        duration = round((run.finished_at - run.started_at).total_seconds() * 1000)
    return EvalCaseResult(
        case_id=case.id,
        title=case.title,
        run_id=run.id,
        run_status=run.status,
        run_error=run.error,
        duration_ms=duration,
        expected=[issue(i, score.found.get(i.id)) for i in case.expected],
        acceptable=[
            issue(i, score.acceptable[i.id]) for i in case.acceptable if i.id in score.acceptable
        ],
        unexpected=[_ref(by_ordinal[o]) for o in score.unexpected],
        dropped=sum(1 for f in findings if f.status != "kept") if scored else 0,
    )


def _totals(results: list[EvalCaseResult], runs: Any) -> EvalTotals:
    finished = [r for r in runs if r.status in TERMINAL]
    known = [r for r in finished if r.input_tokens is not None]
    durations = [c.duration_ms for c in results if c.duration_ms is not None]
    return EvalTotals(
        cases=len(results),
        finished=len(finished),
        failed=sum(1 for r in finished if r.status is not RunStatus.SUCCEEDED),
        expected=sum(len(c.expected) for c in results),
        found=sum(1 for c in results for i in c.expected if i.finding is not None),
        unexpected=sum(len(c.unexpected) for c in results),
        acceptable=sum(len(c.acceptable) for c in results),
        dropped=sum(c.dropped for c in results),
        input_tokens=sum(r.input_tokens for r in known) if known else None,
        output_tokens=sum(r.output_tokens or 0 for r in known) if known else None,
        usage_estimated=any(r.usage_estimated for r in known),
        duration_ms=sum(durations) if durations else None,
    )
