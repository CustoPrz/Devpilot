"""The health endpoint reports database reachability honestly."""

import httpx
from asgi_lifespan import LifespanManager

from devpilot.config import Settings
from devpilot.main import create_app


async def _get_health(database_url: str) -> httpx.Response:
    app = create_app(Settings(database_url=database_url))
    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.get("/health")


async def test_health_ok_when_database_is_reachable(database_url: str) -> None:
    response = await _get_health(database_url)
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


async def test_health_degraded_without_leaking_connection_details() -> None:
    unreachable = "postgresql+asyncpg://nobody:secret-pw@127.0.0.1:1/none"
    response = await _get_health(unreachable)
    assert response.status_code == 503
    assert "secret-pw" not in response.text
    assert response.json() == {"status": "degraded", "database": "unreachable"}
