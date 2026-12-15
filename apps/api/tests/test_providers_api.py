"""Providers endpoint and per-run provider choice."""

from collections.abc import AsyncIterator

import httpx
import pytest
from asgi_lifespan import LifespanManager
from fastapi import FastAPI

from devpilot.config import Settings
from devpilot.main import create_app


@pytest.fixture
async def app(database_url: str) -> AsyncIterator[FastAPI]:
    application = create_app(
        Settings(database_url=database_url, fake_latency_seconds=0, ollama_model="qwen3:8b")
    )
    async with LifespanManager(application):
        yield application


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


def _fake_ollama(app: FastAPI, models: list[str]) -> None:
    def tags(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"models": [{"name": m} for m in models]})

    app.state.providers["ollama"].provider._transport = httpx.MockTransport(tags)


async def test_lists_providers_with_their_readiness(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    _fake_ollama(app, ["qwen3:8b"])
    body = (await client.get("/api/providers")).json()
    assert body == [
        {"id": "fake", "kind": "scripted", "model": "fake/scripted", "state": "ready"},
        {"id": "ollama", "kind": "local", "model": "qwen3:8b", "state": "ready"},
    ]

    _fake_ollama(app, [])
    states = {p["id"]: p["state"] for p in (await client.get("/api/providers")).json()}
    assert states["ollama"] == "model_missing"


async def test_a_run_records_the_chosen_provider_from_creation(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/runs", json={"pr_id": "payments-api-87", "provider": "ollama"}
    )
    assert response.status_code == 201
    run = response.json()
    assert (run["status"], run["provider"], run["model"]) == ("queued", "ollama", "qwen3:8b")


async def test_a_disabled_provider_is_refused(database_url: str) -> None:
    app = create_app(Settings(database_url=database_url, ollama_model=None))
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            ids = [p["id"] for p in (await c.get("/api/providers")).json()]
            response = await c.post(
                "/api/runs", json={"pr_id": "payments-api-87", "provider": "ollama"}
            )
    assert ids == ["fake"]
    assert response.status_code == 409
