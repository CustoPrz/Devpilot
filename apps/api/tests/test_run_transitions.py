"""Run transitions persist atomically with their events and resist concurrent writers."""

import asyncio

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from devpilot.runs import service
from devpilot.runs.domain import InvalidTransitionError, RunStatus
from devpilot.runs.models import Run, RunEvent, Workspace

Sessions = async_sessionmaker[AsyncSession]


async def _new_run(sessions: Sessions) -> object:
    async with sessions.begin() as s:
        ws = Workspace(name="personal")
        s.add(ws)
        await s.flush()
        run = Run(workspace_id=ws.id, agent="code_review", input={"pr": 87})
        s.add(run)
        await s.flush()
        return run.id


async def _events(sessions: Sessions, run_id: object) -> list[tuple[int, dict[str, object]]]:
    async with sessions() as s:
        rows = await s.execute(
            select(RunEvent.seq, RunEvent.payload)
            .where(RunEvent.run_id == run_id)
            .order_by(RunEvent.seq)
        )
        return [(seq, payload) for seq, payload in rows]


async def test_transition_updates_status_timestamps_and_appends_an_event(
    sessions: Sessions,
) -> None:
    run_id = await _new_run(sessions)
    async with sessions.begin() as s:
        await service.transition(s, run_id, RunStatus.QUEUED, RunStatus.RUNNING)  # type: ignore[arg-type]
    async with sessions.begin() as s:
        await service.transition(s, run_id, RunStatus.RUNNING, RunStatus.SUCCEEDED)  # type: ignore[arg-type]

    async with sessions() as s:
        run = await s.get(Run, run_id)
    assert run is not None
    assert run.status is RunStatus.SUCCEEDED
    assert run.started_at is not None
    assert run.finished_at is not None
    assert await _events(sessions, run_id) == [
        (1, {"from": "queued", "to": "running"}),
        (2, {"from": "running", "to": "succeeded"}),
    ]


async def test_invalid_transition_writes_nothing(sessions: Sessions) -> None:
    run_id = await _new_run(sessions)
    with pytest.raises(InvalidTransitionError):
        async with sessions.begin() as s:
            await service.transition(s, run_id, RunStatus.QUEUED, RunStatus.SUCCEEDED)  # type: ignore[arg-type]
    assert await _events(sessions, run_id) == []


async def test_two_concurrent_actors_cannot_both_win(sessions: Sessions) -> None:
    # A user cancels while a worker starts the same queued run: exactly one must succeed.
    run_id = await _new_run(sessions)

    async def attempt(target: RunStatus) -> str:
        try:
            async with sessions.begin() as s:
                await service.transition(s, run_id, RunStatus.QUEUED, target)  # type: ignore[arg-type]
        except service.ConcurrentUpdateError:
            return "lost"
        return "won"

    results = await asyncio.gather(attempt(RunStatus.RUNNING), attempt(RunStatus.CANCELLED))
    assert sorted(results) == ["lost", "won"]
    assert len(await _events(sessions, run_id)) == 1


async def test_event_sequence_has_no_gaps_under_concurrency(sessions: Sessions) -> None:
    run_id = await _new_run(sessions)

    async def add(i: int) -> None:
        async with sessions.begin() as s:
            await service.append_event(s, run_id, "log", {"i": i})  # type: ignore[arg-type]

    await asyncio.gather(*(add(i) for i in range(25)))
    seqs = [seq for seq, _ in await _events(sessions, run_id)]
    assert seqs == list(range(1, 26))
