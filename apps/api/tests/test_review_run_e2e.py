"""End to end: API creates a run, the real worker executes it, the API reports the result."""

from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import httpx
import pytest
from asgi_lifespan import LifespanManager
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from devpilot.config import Settings
from devpilot.jobs.models import Job, JobStatus
from devpilot.main import create_app
from devpilot.runtime import WorkerContext
from devpilot.worker import run_once

LEASE = timedelta(seconds=30)


@pytest.fixture
async def client(
    database_url: str, sessions: async_sessionmaker[AsyncSession]
) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(Settings(database_url=database_url, fake_latency_seconds=0))
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c


@pytest.fixture
def ctx(database_url: str, sessions: async_sessionmaker[AsyncSession]) -> WorkerContext:
    return WorkerContext.build(
        sessions, Settings(database_url=database_url, fake_latency_seconds=0)
    )


async def _create(client: httpx.AsyncClient, pr_id: str = "payments-api-87") -> dict[str, Any]:
    response = await client.post("/api/runs", json={"pr_id": pr_id})
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_full_review_run(client: httpx.AsyncClient, ctx: WorkerContext) -> None:
    run = await _create(client)
    assert run["status"] == "queued"

    assert await run_once(ctx, "w1", LEASE)
    detail = (await client.get(f"/api/runs/{run['id']}")).json()

    assert detail["status"] == "succeeded"
    assert detail["provider"] == "fake"
    assert detail["usage_estimated"] is True
    assert (detail["findings_kept"], detail["findings_dropped"]) == (3, 1)
    names = [s["name"] for s in detail["steps"]]
    assert names[0] == "Snapshot pull request"
    assert names[-1] == "Validate line references"
    assert all(s["state"] == "done" for s in detail["steps"])
    excluded = [f for f in detail["files"] if f["excluded"]]
    assert [f["path"] for f in excluded] == ["deploy/.env.staging"]
    assert "not-a-real-secret" not in (await client.get(f"/api/runs/{run['id']}")).text

    runs = (await client.get("/api/runs")).json()
    assert runs[0]["id"] == run["id"]
    assert runs[0]["findings_kept"] == 3


async def test_pull_request_without_script_finishes_with_no_findings(
    client: httpx.AsyncClient, ctx: WorkerContext
) -> None:
    run = await _create(client, "ledger-ui-212")
    await run_once(ctx, "w1", LEASE)
    detail = (await client.get(f"/api/runs/{run['id']}")).json()
    assert detail["status"] == "succeeded"
    assert detail["findings"] == []


async def test_unknown_pull_request_is_rejected(client: httpx.AsyncClient) -> None:
    response = await client.post("/api/runs", json={"pr_id": "../etc"})
    assert response.status_code == 404


async def test_cancel_queued_run_then_worker_skips_it(
    client: httpx.AsyncClient, ctx: WorkerContext, sessions: async_sessionmaker[AsyncSession]
) -> None:
    run = await _create(client)
    response = await client.post(f"/api/runs/{run['id']}/cancel")
    assert response.json()["status"] == "cancelled"

    await run_once(ctx, "w1", LEASE)
    async with sessions() as s:
        job = (await s.execute(select(Job))).scalar_one()
    assert job.status is JobStatus.DONE  # handled as a no-op, not retried
    detail = (await client.get(f"/api/runs/{run['id']}")).json()
    assert detail["status"] == "cancelled"
    assert detail["steps"] == []

    again = await client.post(f"/api/runs/{run['id']}/cancel")
    assert again.status_code == 409


async def test_redelivered_job_does_not_run_a_finished_review_twice(
    client: httpx.AsyncClient, ctx: WorkerContext, sessions: async_sessionmaker[AsyncSession]
) -> None:
    run = await _create(client)
    await run_once(ctx, "w1", LEASE)
    async with sessions.begin() as s:  # simulate at-least-once redelivery
        await s.execute(text("UPDATE jobs SET status = 'queued'"))
    await run_once(ctx, "w2", LEASE)
    detail = (await client.get(f"/api/runs/{run['id']}")).json()
    assert len(detail["findings"]) == 4  # not 8


async def test_run_interrupted_mid_flight_is_restarted_cleanly(
    client: httpx.AsyncClient, ctx: WorkerContext, sessions: async_sessionmaker[AsyncSession]
) -> None:
    run = await _create(client)
    # A worker started the run, then died: run is RUNNING and its job lease has expired.
    async with sessions.begin() as s:
        await s.execute(text("UPDATE runs SET status = 'running', started_at = now()"))
        await s.execute(
            text(
                "UPDATE jobs SET status = 'running', attempts = 1, "
                "locked_by = 'dead', locked_until = now() - interval '1 second'"
            )
        )
    await run_once(ctx, "w2", LEASE)
    detail = (await client.get(f"/api/runs/{run['id']}")).json()
    assert detail["status"] == "succeeded"
    assert detail["attempts"] == 2
    assert {s["attempt"] for s in detail["steps"]} == {2}


async def test_event_stream_replays_from_last_event_id(
    client: httpx.AsyncClient, ctx: WorkerContext
) -> None:
    run = await _create(client)
    await run_once(ctx, "w1", LEASE)
    headers = {"Last-Event-ID": "3"}
    async with client.stream("GET", f"/api/runs/{run['id']}/events", headers=headers) as r:
        body = "".join([chunk async for chunk in r.aiter_text()])
    ids = [int(line[4:]) for line in body.splitlines() if line.startswith("id: ")]
    assert ids[0] == 4
    assert ids == list(range(4, ids[-1] + 1))
    assert body.rstrip().endswith("data: {}")  # the "end" event
