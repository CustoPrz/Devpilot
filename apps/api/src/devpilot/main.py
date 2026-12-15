"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from devpilot.api import providers, runs, sources
from devpilot.api.deps import ensure_default_workspace
from devpilot.config import Settings, get_settings
from devpilot.db import make_engine, make_sessionmaker
from devpilot.runtime import build_providers
from devpilot.sources.fixture import FixtureSource


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = make_engine(str(settings.database_url))
        app.state.engine = engine
        app.state.sessions = make_sessionmaker(engine)
        app.state.source = FixtureSource(settings.fixtures_dir)
        app.state.providers = build_providers(settings)
        try:
            app.state.workspace_id = await ensure_default_workspace(app.state.sessions)
        except Exception:
            app.state.workspace_id = None  # database down: /health reports it, routes fail
        yield
        await engine.dispose()

    app = FastAPI(title="DevPilot API", version="0.1.0", lifespan=lifespan)
    app.include_router(runs.router)
    app.include_router(sources.router)
    app.include_router(providers.router)

    @app.get("/health", tags=["system"])
    async def health(request: Request) -> JSONResponse:
        """Liveness plus database reachability. Reports which dependency failed, never secrets."""
        try:
            async with request.app.state.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        except Exception:
            return JSONResponse({"status": "degraded", "database": "unreachable"}, status_code=503)
        return JSONResponse({"status": "ok", "database": "ok"})

    return app
