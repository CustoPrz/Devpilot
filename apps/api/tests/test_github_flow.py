"""GitHub mode end to end: sign-in, isolation, a review of a GitHub pull request, webhooks."""

import hashlib
import hmac
import json
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from asgi_lifespan import LifespanManager
from fastapi import FastAPI
from github_fake import (
    API,
    APP_ID,
    CLIENT_ID,
    CLIENT_SECRET,
    WEB,
    FakeGitHub,
    make_private_key,
    sample_pr,
)
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from devpilot.config import Settings
from devpilot.main import create_app
from devpilot.runtime import WorkerContext
from devpilot.worker import run_once

APP_URL = "http://app.test"
WEBHOOK_SECRET = "whsec-test"  # noqa: S105  (test-only signing key)
LEASE = timedelta(seconds=30)
OCTO = {"id": 1, "login": "octo", "name": "Octo Cat", "avatar_url": None}
MALLORY = {"id": 2, "login": "mallory", "name": None, "avatar_url": None}


@pytest.fixture(scope="module")
def key_file(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    pem = make_private_key()
    path = tmp_path_factory.mktemp("gh") / "app.pem"
    path.write_text(pem, encoding="utf-8")
    return path, pem


@pytest.fixture
def github(key_file: tuple[Path, str]) -> FakeGitHub:
    fake = FakeGitHub(private_key_pem=key_file[1])
    fake.installations[11] = {"account": "octo", "repos": {"octo/service": {7: sample_pr()}}}
    fake.installations[22] = {"account": "mallory", "repos": {"mallory/tools": {}}}
    return fake


@pytest.fixture
def settings(database_url: str, key_file: tuple[Path, str]) -> Settings:
    return Settings(
        database_url=database_url,
        fake_latency_seconds=0,
        ollama_model=None,
        public_url=APP_URL,
        github_app_id=APP_ID,
        github_app_slug="devpilot-test",
        github_client_id=CLIENT_ID,
        github_client_secret=SecretStr(CLIENT_SECRET),
        github_private_key_path=key_file[0],
        github_webhook_secret=SecretStr(WEBHOOK_SECRET),
        github_api_url=API,
        github_web_url=WEB,
    )


@pytest.fixture
async def app(
    settings: Settings, github: FakeGitHub, sessions: async_sessionmaker[AsyncSession]
) -> AsyncIterator[FastAPI]:
    application = create_app(settings, github_transport=github.transport())
    async with LifespanManager(application):
        yield application


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=APP_URL)


async def _sign_in(
    client: httpx.AsyncClient, github: FakeGitHub, user: dict[str, Any], installs: list[int]
) -> None:
    login = await client.get("/api/auth/github/login")
    assert login.status_code == 302
    location = urlsplit(login.headers["location"])
    query = parse_qs(location.query)
    assert f"{location.scheme}://{location.netloc}{location.path}" == f"{WEB}/login/oauth/authorize"
    assert query["client_id"] == [CLIENT_ID]
    code = f"code-{user['login']}"
    github.codes[code] = (user, installs)
    done = await client.get(
        "/api/auth/github/callback", params={"code": code, "state": query["state"][0]}
    )
    assert done.status_code == 302
    assert done.headers["location"] == f"{APP_URL}/runs"


async def test_sign_in_creates_a_session_and_never_keeps_the_github_token(
    app: FastAPI, github: FakeGitHub
) -> None:
    async with _client(app) as client:
        before = (await client.get("/api/session")).json()
        assert before["mode"] == "github"
        assert before["user"] is None
        assert (await client.get("/api/runs")).status_code == 401

        await _sign_in(client, github, OCTO, [11])

        session = (await client.get("/api/session")).json()
        assert session["user"]["login"] == "octo"
        assert session["install_url"] == f"{WEB}/apps/devpilot-test/installations/new"
        assert (await client.get("/api/runs")).status_code == 200
        # The user's token was revoked right after use.
        assert github.revoked == ["ghu_code-octo"]

        repos = (await client.get("/api/github/repos")).json()
        assert [r["full_name"] for r in repos["repos"]] == ["octo/service"]

        await client.post("/api/auth/logout")
        assert (await client.get("/api/runs")).status_code == 401


async def test_a_callback_with_a_forged_state_is_refused(app: FastAPI, github: FakeGitHub) -> None:
    async with _client(app) as client:
        await client.get("/api/auth/github/login")
        github.codes["stolen"] = (OCTO, [11])
        response = await client.get(
            "/api/auth/github/callback", params={"code": "stolen", "state": "forged"}
        )
    assert response.headers["location"] == f"{APP_URL}/signin?error=state"
    assert "stolen" in github.codes  # the code was never exchanged


async def test_the_post_install_redirect_restarts_sign_in_instead_of_trusting_its_code(
    app: FastAPI,
) -> None:
    async with _client(app) as client:
        response = await client.get(
            "/api/auth/github/callback",
            params={"code": "from-install", "installation_id": 11, "setup_action": "install"},
        )
    assert response.headers["location"] == f"{APP_URL}/api/auth/github/login"


async def test_a_github_pull_request_is_reviewed_end_to_end(
    app: FastAPI,
    github: FakeGitHub,
    settings: Settings,
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with _client(app) as client:
        await _sign_in(client, github, OCTO, [11])
        pulls = (
            await client.get(
                "/api/github/pulls", params={"installation_id": 11, "repo": "octo/service"}
            )
        ).json()
        assert [(p["number"], p["title"]) for p in pulls] == [(7, "Add retry to the HTTP client")]

        created = await client.post(
            "/api/runs",
            json={"source": "github", "installation_id": 11, "repo": "octo/service", "number": 7},
        )
        assert created.status_code == 201, created.text
        run = created.json()
        assert run["pr"]["url"] == f"{WEB}/octo/service/pull/7"

        ctx = WorkerContext.build(sessions, settings, github_transport=github.transport())
        assert await run_once(ctx, "worker-1", LEASE)

        detail = (await client.get(f"/api/runs/{run['id']}")).json()
    assert detail["status"] == "succeeded", detail["error"]
    snapshot_step = detail["steps"][0]
    assert snapshot_step["input"] == {"source": "github", "pr": "octo/service#7"}
    assert snapshot_step["output"]["excluded"] == ["config/.env.production", "assets/logo.png"]
    # The secret file's content is not stored anywhere in the run.
    assert "not-a-real-key" not in json.dumps(detail)


async def test_workspaces_are_isolated(app: FastAPI, github: FakeGitHub) -> None:
    async with _client(app) as octo, _client(app) as mallory:
        await _sign_in(octo, github, OCTO, [11])
        await _sign_in(mallory, github, MALLORY, [22])
        run = (
            await octo.post(
                "/api/runs",
                json={
                    "source": "github",
                    "installation_id": 11,
                    "repo": "octo/service",
                    "number": 7,
                },
            )
        ).json()

        assert (await mallory.get(f"/api/runs/{run['id']}")).status_code == 404
        assert (await mallory.get("/api/runs")).json() == []
        # Mallory cannot use Octo's installation, even knowing its id.
        stolen = await mallory.post(
            "/api/runs",
            json={"source": "github", "installation_id": 11, "repo": "octo/service", "number": 7},
        )
        assert stolen.status_code == 404
        listed = await mallory.get(
            "/api/github/pulls", params={"installation_id": 11, "repo": "octo/service"}
        )
        assert listed.status_code == 404


def _signed(body: dict[str, Any], event: str, delivery: str) -> dict[str, Any]:
    raw = json.dumps(body).encode()
    sig = "sha256=" + hmac.new(WEBHOOK_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    return {
        "content": raw,
        "headers": {
            "X-Hub-Signature-256": sig,
            "X-GitHub-Event": event,
            "X-GitHub-Delivery": delivery,
            "Content-Type": "application/json",
        },
    }


async def test_webhooks_need_a_valid_signature_and_are_processed_once(
    app: FastAPI, github: FakeGitHub
) -> None:
    uninstall = {"action": "deleted", "installation": {"id": 11}}
    async with _client(app) as client:
        await _sign_in(client, github, OCTO, [11])

        forged = _signed(uninstall, "installation", "d-1")
        forged["headers"]["X-Hub-Signature-256"] = "sha256=" + "0" * 64
        assert (await client.post("/api/webhooks/github", **forged)).status_code == 401
        assert len((await client.get("/api/github/repos")).json()["repos"]) == 1

        first = await client.post(
            "/api/webhooks/github", **_signed(uninstall, "installation", "d-2")
        )
        assert first.json() == {"result": "processed", "detail": "installation_deleted"}
        again = await client.post(
            "/api/webhooks/github", **_signed(uninstall, "installation", "d-2")
        )
        assert again.json()["result"] == "duplicate"

        # Uninstalled: its repositories are gone at once, and it cannot start runs.
        assert (await client.get("/api/github/repos")).json()["repos"] == []
        refused = await client.post(
            "/api/runs",
            json={"source": "github", "installation_id": 11, "repo": "octo/service", "number": 7},
        )
        assert refused.status_code == 404


async def test_cross_site_writes_are_refused(app: FastAPI, github: FakeGitHub) -> None:
    async with _client(app) as client:
        await _sign_in(client, github, OCTO, [11])
        body = {"source": "github", "installation_id": 11, "repo": "octo/service", "number": 7}
        evil = await client.post("/api/runs", json=body, headers={"Origin": "https://evil.test"})
        site = await client.post("/api/runs", json=body, headers={"Sec-Fetch-Site": "cross-site"})
        same = await client.post("/api/runs", json=body, headers={"Origin": APP_URL})
    assert (evil.status_code, site.status_code) == (403, 403)
    assert same.status_code == 201
