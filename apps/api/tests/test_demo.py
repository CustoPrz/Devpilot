"""Public demo: hosted Postgres URLs, abuse limits, recorded runs, single-origin web app."""

import json
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from asgi_lifespan import LifespanManager
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from devpilot.config import Settings
from devpilot.demo.guard import WriteLimiter, client_ip, prune_visitor_data
from devpilot.demo.recorded import seed_recorded
from devpilot.main import create_app
from devpilot.runs.models import Run

REPO = Path(__file__).resolve().parents[3]


def test_provider_urls_become_asyncpg_urls() -> None:
    s = Settings(
        database_url="postgresql://u:p@ep-x.eu-central-1.aws.neon.tech/neondb"
        "?sslmode=require&channel_binding=require"
    )
    url = str(s.database_url)
    assert url.startswith("postgresql+asyncpg://u:p@ep-x.eu-central-1.aws.neon.tech/neondb")
    assert url.endswith("?ssl=require")
    assert str(Settings(database_url="postgres://u:p@h/db").database_url).startswith(
        "postgresql+asyncpg://"
    )


def test_client_ip_takes_the_proxy_appended_hop_not_the_forgeable_first_one() -> None:
    assert client_ip("6.6.6.6, 203.0.113.9", "10.0.0.1") == "203.0.113.9"
    assert client_ip(None, "10.0.0.1") == "10.0.0.1"


def test_limiter_caps_each_client_and_the_total_within_an_hour() -> None:
    limiter = WriteLimiter(per_client=2, total=3)
    assert [limiter.allow("a", now=0), limiter.allow("a", now=1)] == [True, True]
    assert not limiter.allow("a", now=2)
    assert limiter.allow("b", now=3)
    assert not limiter.allow("c", now=4)  # total reached
    assert limiter.allow("a", now=3601)  # the window slid past the first hits


def test_demo_never_enables_github_or_the_local_model() -> None:
    s = Settings(
        database_url="postgresql+asyncpg://u:p@h/db",
        demo=True,
        github_app_id="1",
        github_app_slug="x",
        github_client_id="c",
        github_client_secret="not-a-secret",  # noqa: S106
        github_private_key_path=Path("k.pem"),
        ollama_model="qwen3:8b",
    )
    assert s.auth_mode == "local"
    from devpilot.runtime import build_providers

    assert list(build_providers(s)) == ["fake"]


# --- Recorded runs ----------------------------------------------------------------------------


def _recorded() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((REPO / "demo" / "recorded.json").read_text("utf-8"))
    return data


def test_recorded_runs_are_only_real_models_on_sample_pull_requests() -> None:
    data = _recorded()
    assert data["runs"], "demo/recorded.json has no runs"
    for run in data["runs"]:
        assert run["input"]["source"] == "fixture"
        assert run["provider"] == "ollama"
        assert "workspace_id" not in run


async def test_seeding_is_idempotent_and_marks_runs_recorded(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    data = _recorded()
    first = await seed_recorded(sessions, data)
    second = await seed_recorded(sessions, data)
    assert (first, second) == (len(data["runs"]), 0)
    async with sessions() as s:
        flags = (await s.execute(select(Run.input["recorded"].astext))).scalars().all()
    assert flags
    assert all(f == "true" for f in flags)


async def test_recorded_runs_and_evals_are_labelled_and_new_ones_are_not(
    sessions: async_sessionmaker[AsyncSession], client: httpx.AsyncClient
) -> None:
    await seed_recorded(sessions, _recorded())
    assert (await client.post("/api/runs", json={"pr_id": "ledger-ui-212"})).status_code == 201
    assert (await client.post("/api/evals", json={"provider": "fake"})).status_code == 201

    runs = (await client.get("/api/runs")).json()
    assert {(r["provider"], r["recorded"]) for r in runs} == {("ollama", True), ("fake", False)}
    evals = (await client.get("/api/evals")).json()
    assert {(e["provider"], e["recorded"]) for e in evals} == {("ollama", True), ("fake", False)}


async def test_pruning_removes_old_visitor_runs_and_keeps_recorded_ones(
    sessions: async_sessionmaker[AsyncSession], client: httpx.AsyncClient
) -> None:
    await seed_recorded(sessions, _recorded())
    created = await client.post("/api/runs", json={"pr_id": "ledger-ui-212"})
    assert created.status_code == 201
    async with sessions.begin() as s:
        await s.execute(update(Run).values(created_at=func.now() - timedelta(days=3)))
    assert await prune_visitor_data(sessions, timedelta(hours=24)) == 1
    async with sessions() as s:
        left = (await s.execute(select(func.count()).select_from(Run))).scalar_one()
    assert left == len(_recorded()["runs"])


# --- The demo app -----------------------------------------------------------------------------


@pytest.fixture
def web_build(tmp_path: Path) -> Path:
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "index.html").write_text("<!doctype html><div id=root></div>", encoding="utf-8")
    (tmp_path / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    return tmp_path


@pytest.fixture
async def client(
    database_url: str, sessions: async_sessionmaker[AsyncSession], web_build: Path
) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(
        Settings(
            database_url=database_url,
            fake_latency_seconds=0,
            demo=True,
            static_dir=web_build,
            demo_writes_per_hour=3,
        )
    )
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c


async def test_demo_session_and_providers(client: httpx.AsyncClient) -> None:
    session = (await client.get("/api/session")).json()
    assert (session["mode"], session["demo"]) == ("local", True)
    assert [p["id"] for p in (await client.get("/api/providers")).json()] == ["fake"]


async def test_visitor_writes_are_rate_limited(client: httpx.AsyncClient) -> None:
    codes = [
        (await client.post("/api/runs", json={"pr_id": "ledger-ui-212"})).status_code
        for _ in range(4)
    ]
    assert codes == [201, 201, 201, 429]
    # Reading is never limited.
    assert (await client.get("/api/runs")).status_code == 200


async def test_web_app_is_served_with_client_side_routes(client: httpx.AsyncClient) -> None:
    deep = await client.get("/runs/some-run-id")
    assert deep.status_code == 200
    assert "id=root" in deep.text
    assert (await client.get("/assets/app.js")).text == "console.log(1)"
    assert (await client.get("/favicon.svg")).status_code == 200
    # API paths never fall back to the page, and nothing outside the build is reachable.
    assert (await client.get("/api/nope")).status_code == 404
    assert "id=root" in (await client.get("/../pyproject.toml")).text


@pytest.mark.parametrize(
    ("headers", "allowed"),
    [
        ({"sec-fetch-site": "same-origin", "origin": "https://demo.example.dev"}, True),
        ({"sec-fetch-site": "same-site", "origin": "https://evil.example.dev"}, False),
        ({"sec-fetch-site": "cross-site", "origin": "https://evil.test"}, False),
        ({"origin": "https://evil.test"}, False),
    ],
)
async def test_writes_must_come_from_the_page_itself(
    client: httpx.AsyncClient, headers: dict[str, str], allowed: bool
) -> None:
    response = await client.post("/api/runs", json={"pr_id": "ledger-ui-212"}, headers=headers)
    assert (response.status_code != 403) is allowed
