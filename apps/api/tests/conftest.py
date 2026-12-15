"""Test database lifecycle (ADR-0008).

The suite never starts a database. It connects to the server in DEVPILOT_DATABASE_URL,
creates a uniquely named throwaway database, migrates it with Alembic, and drops it at the end.
Each test then gets a clean schema by truncating all tables.
"""

import asyncio
import os
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import asyncpg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from devpilot.config import get_settings
from devpilot.db import make_engine, make_sessionmaker

API_ROOT = Path(__file__).resolve().parents[1]

# A developer's apps/api/.env may configure a real GitHub App. Tests decide their own mode:
# blank these here (environment variables override .env), and GitHub tests pass explicit
# settings that point at tests/github_fake.py.
for _key in (
    "DEVPILOT_GITHUB_APP_ID",
    "DEVPILOT_GITHUB_APP_SLUG",
    "DEVPILOT_GITHUB_CLIENT_ID",
    "DEVPILOT_GITHUB_CLIENT_SECRET",
    "DEVPILOT_GITHUB_WEBHOOK_SECRET",
):
    os.environ[_key] = ""


def _plain_dsn(url: str, database: str) -> str:
    """asyncpg wants postgresql://, not SQLAlchemy's postgresql+asyncpg://."""
    return (
        make_url(url)
        .set(drivername="postgresql", database=database)
        .render_as_string(hide_password=False)
    )


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    base = os.environ.get("DEVPILOT_DATABASE_URL") or str(get_settings().database_url)
    name = f"devpilot_test_{uuid.uuid4().hex[:10]}"
    admin = _plain_dsn(base, "postgres")

    async def _admin(sql: str) -> None:
        conn = await asyncpg.connect(admin)
        try:
            await conn.execute(sql)
        finally:
            await conn.close()

    asyncio.run(_admin(f'CREATE DATABASE "{name}"'))
    url = make_url(base).set(database=name).render_as_string(hide_password=False)
    cfg = Config(str(API_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(cfg, "head")
    try:
        yield url
    finally:
        asyncio.run(_admin(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))


@pytest.fixture(scope="session")
async def engine(database_url: str) -> AsyncIterator[AsyncEngine]:
    eng = make_engine(database_url)
    yield eng
    await eng.dispose()


@pytest.fixture
async def sessions(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE jobs, findings, run_events, runs, workspaces CASCADE"))
    return make_sessionmaker(engine)
