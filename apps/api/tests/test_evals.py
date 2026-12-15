"""Eval Lab: deterministic scoring, and a full evaluation through the API and the real worker."""

from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from asgi_lifespan import LifespanManager
from fastapi import FastAPI
from github_fake import FakeGitHub
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from test_github_flow import (  # noqa: F401  (shared fixtures)
    MALLORY,
    OCTO,
    _client,
    _sign_in,
    app,
    github,
    key_file,
    settings,
)

from devpilot.config import Settings
from devpilot.evals.cases import EvalCase, ExpectedIssue, load_suite
from devpilot.evals.score import Located, score_case
from devpilot.main import create_app
from devpilot.runtime import WorkerContext
from devpilot.worker import run_once

LEASE = timedelta(seconds=30)


def _issue(id: str, file: str, a: int, b: int) -> ExpectedIssue:
    return ExpectedIssue(id=id, file=file, lines=(a, b), title=id)


CASE = EvalCase(
    id="c",
    pr_id="p",
    title="t",
    expected=[_issue("x", "a.py", 10, 12), _issue("y", "a.py", 20, 20)],
    acceptable=[_issue("z", "b.py", 1, 5)],
)


def test_matches_by_file_and_line_range() -> None:
    score = score_case(CASE, [Located(0, "a.py", 11), Located(1, "a.py", 20)])
    assert score.found == {"x": 0, "y": 1}
    assert score.missed == []
    assert score.unexpected == []


def test_wrong_file_or_line_outside_range_does_not_match() -> None:
    score = score_case(CASE, [Located(0, "b.py", 11), Located(1, "a.py", 13)])
    assert score.found == {}
    assert score.missed == ["x", "y"]
    # b.py:11 is outside the acceptable range too, so both are unexpected.
    assert score.unexpected == [0, 1]


def test_matching_is_one_to_one() -> None:
    # Two findings on the same issue count it once; the second is unexpected.
    score = score_case(CASE, [Located(0, "a.py", 10), Located(1, "a.py", 12)])
    assert score.found == {"x": 0}
    assert score.unexpected == [1]


def test_acceptable_is_neither_found_nor_unexpected() -> None:
    score = score_case(CASE, [Located(0, "b.py", 3)])
    assert score.acceptable == {"z": 0}
    assert score.found == {}
    assert score.unexpected == []
    assert score.missed == ["x", "y"]


def test_issue_lines_must_be_an_increasing_range() -> None:
    with pytest.raises(ValueError, match="increasing"):
        _issue("bad", "a.py", 5, 2)


def test_shipped_suite_loads_and_points_at_existing_fixtures() -> None:
    defaults = Settings()
    cases = load_suite(defaults.evals_dir)
    assert {c.id for c in cases} >= {"payments-api-87", "linkshelf-1", "ledger-ui-212"}
    for c in cases:
        assert (defaults.fixtures_dir / c.pr_id / "pr.json").is_file(), c.id
        for i in [*c.expected, *c.acceptable]:
            head = defaults.fixtures_dir / c.pr_id / "head" / i.file
            assert head.is_file(), (c.id, i.id)
            # The answer key must point at lines that exist in the head version.
            assert i.lines[1] <= len(head.read_text(encoding="utf-8").splitlines()), (c.id, i.id)


# --- Through the API and the worker -----------------------------------------------------------


@pytest.fixture
async def client(
    database_url: str, sessions: async_sessionmaker[AsyncSession]
) -> AsyncIterator[httpx.AsyncClient]:
    local = create_app(Settings(database_url=database_url, fake_latency_seconds=0))
    async with LifespanManager(local):
        transport = httpx.ASGITransport(app=local)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c


@pytest.fixture
def ctx(database_url: str, sessions: async_sessionmaker[AsyncSession]) -> WorkerContext:
    return WorkerContext.build(
        sessions, Settings(database_url=database_url, fake_latency_seconds=0)
    )


async def _drain(ctx: WorkerContext) -> None:
    while await run_once(ctx, "w1", LEASE):
        pass


async def test_full_evaluation_with_the_scripted_reviewer(
    client: httpx.AsyncClient, ctx: WorkerContext
) -> None:
    created = await client.post("/api/evals", json={"provider": "fake"})
    assert created.status_code == 201, created.text
    ev: dict[str, Any] = created.json()
    assert ev["status"] == "running"
    assert ev["totals"]["finished"] == 0

    await _drain(ctx)
    detail = (await client.get(f"/api/evals/{ev['id']}")).json()
    assert detail["status"] == "finished"
    cases = {c["case_id"]: c for c in detail["cases"]}

    # The scripted reviewer finds both seeded defects in payments-api-87, plus the acceptable
    # Retry-After note; its finding outside the diff is dropped by validation.
    pay = cases["payments-api-87"]
    assert [i["finding"] is not None for i in pay["expected"]] == [True, True]
    assert [a["issue"]["id"] for a in pay["acceptable"]] == ["missing-retry-after"]
    assert pay["unexpected"] == []
    assert pay["dropped"] == 1
    # It has no script for linkshelf-1, so it misses all three there.
    assert all(i["finding"] is None for i in cases["linkshelf-1"]["expected"])
    assert cases["ledger-ui-212"]["unexpected"] == []

    totals = detail["totals"]
    assert (totals["found"], totals["expected"], totals["unexpected"]) == (2, 5, 0)
    assert (totals["finished"], totals["failed"]) == (totals["cases"], 0)

    # Each case is an ordinary run, open in the inspector but kept out of the Runs list.
    run = await client.get(f"/api/runs/{pay['run_id']}")
    assert run.status_code == 200
    assert pay["run_id"] not in {r["id"] for r in (await client.get("/api/runs")).json()}
    assert [e["id"] for e in (await client.get("/api/evals")).json()] == [ev["id"]]


async def test_unknown_or_foreign_evaluation_is_404(client: httpx.AsyncClient) -> None:
    missing = await client.get("/api/evals/00000000-0000-0000-0000-000000000000")
    assert missing.status_code == 404


async def test_suite_pointing_at_a_missing_fixture_is_refused(
    database_url: str, sessions: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    (tmp_path / "code-review").mkdir()
    (tmp_path / "code-review" / "ghost.json").write_text(
        '{"id": "ghost", "pr_id": "no-such-pr", "title": "t", "expected": []}', encoding="utf-8"
    )
    local = create_app(
        Settings(database_url=database_url, fake_latency_seconds=0, evals_dir=tmp_path)
    )
    async with LifespanManager(local):
        transport = httpx.ASGITransport(app=local)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            response = await c.post("/api/evals", json={"provider": "fake"})
    assert response.status_code == 409
    assert response.json()["detail"] == "suite_invalid"


async def test_another_workspace_cannot_see_an_evaluation(
    app: FastAPI,  # noqa: F811
    github: FakeGitHub,  # noqa: F811
) -> None:
    async with _client(app) as octo, _client(app) as mallory:
        await _sign_in(octo, github, OCTO, [11])
        await _sign_in(mallory, github, MALLORY, [22])
        ev = (await octo.post("/api/evals", json={"provider": "fake"})).json()
        seen = await mallory.get(f"/api/evals/{ev['id']}")
        listed = (await mallory.get("/api/evals")).json()
        run = await mallory.get(f"/api/runs/{ev['id']}")
    assert (seen.status_code, run.status_code) == (404, 404)
    assert listed == []
