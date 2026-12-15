"""FastAPI application factory."""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import text

from devpilot.api import actions, auth, evals, github, providers, runs, sources
from devpilot.api.deps import ensure_local_workspace
from devpilot.config import Settings, get_settings
from devpilot.db import make_engine, make_sessionmaker
from devpilot.runtime import build_github, build_providers
from devpilot.sources.fixture import FixtureSource

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
# Authenticated by their own signature, and called by GitHub, not by a browser.
CSRF_EXEMPT = ("/api/webhooks/",)


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def create_app(
    settings: Settings | None = None, github_transport: httpx.AsyncBaseTransport | None = None
) -> FastAPI:
    settings = settings or get_settings()
    public_origin = _origin(settings.public_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = make_engine(str(settings.database_url))
        app.state.settings = settings
        app.state.engine = engine
        app.state.sessions = make_sessionmaker(engine)
        app.state.source = FixtureSource(settings.fixtures_dir)
        app.state.providers = build_providers(settings)
        gh = build_github(settings, github_transport)
        app.state.github, app.state.oauth = gh if gh else (None, None)
        try:
            app.state.workspace_id = await ensure_local_workspace(app.state.sessions)
        except Exception:
            app.state.workspace_id = None  # database down: /health reports it, routes fail
        yield
        await engine.dispose()

    app = FastAPI(title="DevPilot API", version="0.1.0", lifespan=lifespan)

    @app.middleware("http")
    async def reject_cross_site_writes(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """CSRF defence in depth on top of SameSite=Lax cookies: a state-changing request
        must come from the app's own origin. Browsers send these headers on every such
        request; clients without them (tests, curl) carry no session cookie to abuse."""
        if request.method not in SAFE_METHODS and not request.url.path.startswith(CSRF_EXEMPT):
            site = request.headers.get("sec-fetch-site")
            origin = request.headers.get("origin")
            if site == "cross-site" or (origin is not None and origin != public_origin):
                return JSONResponse({"detail": "Cross-site request refused."}, status_code=403)
        return await call_next(request)

    app.include_router(auth.router)
    app.include_router(actions.router)
    app.include_router(evals.router)
    app.include_router(runs.router)
    app.include_router(sources.router)
    app.include_router(providers.router)
    app.include_router(github.router)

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
