"""FastAPI application factory."""

import asyncio
import contextlib
import logging
import os
import socket
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from devpilot.api import actions, auth, evals, github, providers, runs, sources
from devpilot.api.deps import ensure_local_workspace
from devpilot.config import Settings, get_settings
from devpilot.db import make_engine, make_sessionmaker
from devpilot.demo.guard import WriteLimiter, client_ip, open_jobs, prune_visitor_data
from devpilot.runtime import WorkerContext, build_github, build_providers
from devpilot.sources.fixture import FixtureSource

log = logging.getLogger("devpilot.api")

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
# Visitor writes that start work; in the public demo they are rate limited.
DEMO_LIMITED = ("/api/runs", "/api/evals")
PRUNE_EVERY_SECONDS = 3600.0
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
        worker = (
            asyncio.create_task(_in_process_worker(app, settings))
            if settings.worker_in_process
            else None
        )
        yield
        if worker is not None:
            worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await worker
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
            # Browsers set Sec-Fetch-Site themselves and pages cannot forge it, so a
            # same-origin request is trusted whatever host name served the app (a platform
            # URL or a custom domain). Without it, fall back to comparing Origin.
            if site is not None:
                refused = site not in ("same-origin", "none")
            else:
                refused = origin is not None and origin != public_origin
            if refused:
                return JSONResponse({"detail": "Cross-site request refused."}, status_code=403)
        return await call_next(request)

    if settings.demo:
        limiter = WriteLimiter(settings.demo_writes_per_hour, settings.demo_writes_per_hour_total)

        @app.middleware("http")
        async def demo_limits(
            request: Request, call_next: Callable[[Request], Awaitable[Response]]
        ) -> Response:
            """Public demo: bound what a visitor can start (docs/deployment.md)."""
            if request.method == "POST" and request.url.path.startswith(DEMO_LIMITED):
                peer = request.client.host if request.client else None
                ip = client_ip(request.headers.get("x-forwarded-for"), peer)
                if not limiter.allow(ip):
                    return JSONResponse({"detail": "demo_rate_limited"}, status_code=429)
                if await open_jobs(request.app.state.sessions) >= settings.demo_max_open_jobs:
                    return JSONResponse({"detail": "demo_busy"}, status_code=429)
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

    if settings.static_dir is not None:
        _serve_web_app(app, settings.static_dir)
    return app


def _serve_web_app(app: FastAPI, root: Path) -> None:
    """Serve the built single-page app from the API, so the demo is one origin and one service.
    Unknown paths outside /api get index.html and the client router takes over."""
    index = root / "index.html"
    app.mount("/assets", StaticFiles(directory=root / "assets"), name="assets")

    # Top-level files of the build (favicon and similar), listed once at start: a request can
    # only ever name one of these, never a path outside the build folder.
    top_level = {p.name: p for p in root.iterdir() if p.is_file() and p.name != "index.html"}

    @app.get("/{path:path}", include_in_schema=False)
    async def web_app(path: str) -> Response:
        if path.startswith("api/"):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        if path in top_level:
            return FileResponse(top_level[path])
        return FileResponse(index, headers={"Cache-Control": "no-cache"})


async def _in_process_worker(app: FastAPI, settings: Settings) -> None:
    """The worker loop inside the API process, for single-service deployments (the demo).
    Same handlers and queue as the separate worker; also prunes visitor data hourly."""
    ctx = WorkerContext.build(app.state.sessions, settings)
    worker_id = f"{socket.gethostname()}:{os.getpid()}:api"
    lease = timedelta(seconds=settings.job_lease_seconds)
    loop = asyncio.get_running_loop()
    next_prune = 0.0
    from devpilot.worker import run_once

    log.info("in-process worker %s started (providers: %s)", worker_id, ", ".join(ctx.providers))
    while True:
        try:
            if settings.demo and loop.time() >= next_prune:
                pruned = await prune_visitor_data(
                    app.state.sessions, timedelta(hours=settings.demo_retention_hours)
                )
                if pruned:
                    log.info("pruned %d visitor runs and evaluations", pruned)
                next_prune = loop.time() + PRUNE_EVERY_SECONDS
            if not await run_once(ctx, worker_id, lease):
                await asyncio.sleep(settings.job_poll_interval_seconds)
        except asyncio.CancelledError:
            raise
        except Exception:
            # Never let one bad iteration stop the only worker; the queue retries the job.
            log.exception("in-process worker iteration failed")
            await asyncio.sleep(5)
