"""Gate (ADR-0006, ADR-0011): a review reaches GitHub only as approved, exactly once."""

from datetime import timedelta
from typing import Any
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from github_fake import FakeGitHub
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from test_github_flow import (  # noqa: F401  (shared fixtures)
    LEASE,
    MALLORY,
    OCTO,
    _client,
    _sign_in,
    app,
    github,
    key_file,
    settings,
)

from devpilot.actions.executor import handle_execute_action
from devpilot.actions.models import Approval
from devpilot.actions.render import marker
from devpilot.actions.service import EXECUTE_JOB
from devpilot.config import Settings
from devpilot.github.client import GitHubError
from devpilot.jobs import queue
from devpilot.reviews.models import Finding
from devpilot.runtime import WorkerContext
from devpilot.worker import run_once

PR = {"source": "github", "installation_id": 11, "repo": "octo/service", "number": 7}


async def _reviewed_run_with_finding(
    client: httpx.AsyncClient,
    ctx: WorkerContext,
    sessions: async_sessionmaker[AsyncSession],
) -> tuple[str, str]:
    """A succeeded GitHub run with one kept finding on a commentable line."""
    run = (await client.post("/api/runs", json=PR)).json()
    assert await run_once(ctx, "worker-1", LEASE)
    async with sessions.begin() as s:
        finding = Finding(
            run_id=UUID(run["id"]),
            ordinal=0,
            status="kept",
            file="src/client.py",
            line=2,
            severity="medium",
            confidence="high",
            title="Timeout raised sixfold without a test",
            body="TIMEOUT goes from 5 to 30 seconds; nothing covers the slower failure path.",
        )
        s.add(finding)
        await s.flush()
        finding_id = str(finding.id)
    return run["id"], finding_id


@pytest.fixture
def ctx(
    settings: Settings,  # noqa: F811
    github: FakeGitHub,  # noqa: F811
    sessions: async_sessionmaker[AsyncSession],
) -> WorkerContext:
    return WorkerContext.build(sessions, settings, github_transport=github.transport())


async def _propose(client: httpx.AsyncClient, run_id: str, finding_id: str) -> dict[str, Any]:
    response = await client.post(f"/api/runs/{run_id}/actions", json={"finding_ids": [finding_id]})
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


async def _claim(ctx: WorkerContext) -> Any:
    async with ctx.sessions.begin() as s:
        return await queue.claim(s, "worker-1", LEASE, kinds=[EXECUTE_JOB])


async def test_an_approved_review_is_posted_once_with_a_write_only_token(
    app: FastAPI,  # noqa: F811
    github: FakeGitHub,  # noqa: F811
    ctx: WorkerContext,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    github.app_permissions["pull_requests"] = "write"
    async with _client(app) as client:
        await _sign_in(client, github, OCTO, [11])
        run_id, finding_id = await _reviewed_run_with_finding(client, ctx, sessions)
        action = await _propose(client, run_id, finding_id)
        assert action["status"] == "proposed"
        assert action["payload"]["event"] == "COMMENT"
        assert action["payload"]["comments"][0]["path"] == "src/client.py"

        # Nothing is written to GitHub before a person approves.
        assert github.reviews == {}
        approved = await client.post(
            f"/api/actions/{action['id']}/approve",
            json={"payload_sha256": action["payload_sha256"]},
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["status"] == "approved"

        assert await run_once(ctx, "worker-1", LEASE)
        done = (await client.get(f"/api/actions/{action['id']}")).json()

    assert done["status"] == "executed", done["error_code"]
    posted = github.reviews[("octo/service", 7)]
    assert len(posted) == 1
    # GitHub received exactly the approved payload.
    assert posted[0]["body"] == action["payload"]["body"]
    assert posted[0]["comments"] == action["payload"]["comments"]
    assert marker(UUID(action["id"])) in posted[0]["body"]
    assert done["external_url"] == posted[0]["html_url"]
    assert [e["type"] for e in done["events"]] == ["proposed", "approved", "executing", "executed"]
    assert done["events"][1]["actor"] == "octo"
    # The write token was asked for pull_requests:write and nothing else; reviews stayed read-only.
    write_requests = [r for r in github.token_requests if "write" in r["permissions"].values()]
    assert write_requests == [{"permissions": {"pull_requests": "write"}}]

    # A duplicate delivery of the same job does nothing.
    job = await _claim(ctx)
    assert job is None
    async with sessions() as s:
        approval = await s.get(Approval, UUID(action["id"]))
    assert approval is not None
    assert approval.consumed_at is not None


async def test_a_lost_response_is_recovered_without_posting_twice(
    app: FastAPI,  # noqa: F811
    github: FakeGitHub,  # noqa: F811
    ctx: WorkerContext,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    github.app_permissions["pull_requests"] = "write"
    github.lose_review_responses = 1
    async with _client(app) as client:
        await _sign_in(client, github, OCTO, [11])
        run_id, finding_id = await _reviewed_run_with_finding(client, ctx, sessions)
        action = await _propose(client, run_id, finding_id)
        await client.post(
            f"/api/actions/{action['id']}/approve",
            json={"payload_sha256": action["payload_sha256"]},
        )
        job = await _claim(ctx)
        # GitHub stored the review but the answer was lost: the attempt fails transiently.
        with pytest.raises(GitHubError):
            await handle_execute_action(job, ctx)
        # The retry finds the review by its marker instead of posting a second one.
        job.attempts += 1
        await handle_execute_action(job, ctx)
        done = (await client.get(f"/api/actions/{action['id']}")).json()

    assert len(github.reviews[("octo/service", 7)]) == 1
    assert done["status"] == "executed"
    assert done["events"][-1]["detail"]["recovered"] is True
    assert "attempt_restarted" in [e["type"] for e in done["events"]]


async def test_approving_other_content_than_stored_approves_nothing(
    app: FastAPI,  # noqa: F811
    github: FakeGitHub,  # noqa: F811
    ctx: WorkerContext,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with _client(app) as client:
        await _sign_in(client, github, OCTO, [11])
        run_id, finding_id = await _reviewed_run_with_finding(client, ctx, sessions)
        action = await _propose(client, run_id, finding_id)
        refused = await client.post(
            f"/api/actions/{action['id']}/approve", json={"payload_sha256": "0" * 64}
        )
        after = (await client.get(f"/api/actions/{action['id']}")).json()
    assert (refused.status_code, refused.json()["detail"]) == (409, "hash_mismatch")
    assert after["status"] == "proposed"
    assert await _claim(ctx) is None


@pytest.mark.parametrize(
    ("setup", "code"),
    [
        ("head_moved", "stale_head"),
        ("no_write_permission", "permission_missing"),
        ("approval_expired", "approval_expired"),
    ],
)
async def test_execution_refuses_when_what_was_approved_no_longer_holds(
    app: FastAPI,  # noqa: F811
    github: FakeGitHub,  # noqa: F811
    ctx: WorkerContext,
    sessions: async_sessionmaker[AsyncSession],
    setup: str,
    code: str,
) -> None:
    if setup != "no_write_permission":
        github.app_permissions["pull_requests"] = "write"
    async with _client(app) as client:
        await _sign_in(client, github, OCTO, [11])
        run_id, finding_id = await _reviewed_run_with_finding(client, ctx, sessions)
        action = await _propose(client, run_id, finding_id)
        await client.post(
            f"/api/actions/{action['id']}/approve",
            json={"payload_sha256": action["payload_sha256"]},
        )
        if setup == "head_moved":
            github.installations[11]["repos"]["octo/service"][7].head_sha = "newer-commit"
        if setup == "approval_expired":
            async with sessions.begin() as s:
                await s.execute(
                    update(Approval)
                    .where(Approval.action_id == UUID(action["id"]))
                    .values(expires_at=Approval.approved_at - timedelta(minutes=1))
                )
        assert await run_once(ctx, "worker-1", LEASE)
        done = (await client.get(f"/api/actions/{action['id']}")).json()
    assert (done["status"], done["error_code"]) == ("failed", code)
    assert github.reviews.get(("octo/service", 7), []) == []


async def test_another_workspace_cannot_see_or_approve_an_action(
    app: FastAPI,  # noqa: F811
    github: FakeGitHub,  # noqa: F811
    ctx: WorkerContext,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with _client(app) as octo, _client(app) as mallory:
        await _sign_in(octo, github, OCTO, [11])
        await _sign_in(mallory, github, MALLORY, [22])
        run_id, finding_id = await _reviewed_run_with_finding(octo, ctx, sessions)
        action = await _propose(octo, run_id, finding_id)
        seen = await mallory.get(f"/api/actions/{action['id']}")
        approve = await mallory.post(
            f"/api/actions/{action['id']}/approve",
            json={"payload_sha256": action["payload_sha256"]},
        )
        listed = (await mallory.get("/api/actions", params={"filter": "all"})).json()
        propose = await mallory.post(
            f"/api/runs/{run_id}/actions", json={"finding_ids": [finding_id]}
        )
    assert (seen.status_code, approve.status_code, propose.status_code) == (404, 404, 404)
    assert listed == []


async def test_one_open_proposal_per_run_and_samples_are_never_published(
    app: FastAPI,  # noqa: F811
    github: FakeGitHub,  # noqa: F811
    ctx: WorkerContext,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with _client(app) as client:
        await _sign_in(client, github, OCTO, [11])
        run_id, finding_id = await _reviewed_run_with_finding(client, ctx, sessions)
        first = await _propose(client, run_id, finding_id)
        again = await _propose(client, run_id, finding_id)
        assert again["id"] == first["id"]

        sample = (await client.post("/api/runs", json={"pr_id": "payments-api-87"})).json()
        assert await run_once(ctx, "worker-1", LEASE)
        detail = (await client.get(f"/api/runs/{sample['id']}")).json()
        kept = [f["id"] for f in detail["findings"] if f["status"] == "kept"]
        proposal = await _propose(client, sample["id"], kept[0])
        refused = await client.post(
            f"/api/actions/{proposal['id']}/approve",
            json={"payload_sha256": proposal["payload_sha256"]},
        )
    assert (refused.status_code, refused.json()["detail"]) == (422, "sample_target")
    async with sessions() as s:
        assert (await s.execute(select(Approval))).scalars().all() == []
