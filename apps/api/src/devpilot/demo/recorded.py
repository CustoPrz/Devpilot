"""Recorded real runs for the public demo (docs/deployment.md).

The demo cannot run a real model: local models need the author's GPU and hosted ones are off
until a budget exists (ADR-0005, ADR-0009). So the runs that a local model really made on the
sample pull requests are exported from a development database and loaded into the demo,
unchanged apart from the workspace they belong to. They are marked `recorded` in the run input,
and the UI says so. Runs on real GitHub repositories are never exported.

    uv run devpilot-demo-export   # development database -> demo/recorded.json
    uv run devpilot-demo-seed     # demo/recorded.json -> the configured database (idempotent)
"""

import asyncio
import enum
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, Table, Uuid, or_, select
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from devpilot.api.deps import ensure_local_workspace
from devpilot.config import Settings, get_settings
from devpilot.db import make_engine, make_sessionmaker
from devpilot.evals.models import EvalRun
from devpilot.reviews.models import Finding
from devpilot.runs.models import Run, RunEvent

FORMAT = 1
RECORDED_PROVIDERS = ("ollama",)  # real models only; visitors can run the scripted one live
TABLES: list[Table] = [
    EvalRun.__table__,  # type: ignore[list-item]
    Run.__table__,  # type: ignore[list-item]
    RunEvent.__table__,  # type: ignore[list-item]
    Finding.__table__,  # type: ignore[list-item]
]


def _encode(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, enum.Enum):
        return value.value
    return value


def _decode(table: Table, row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, value in row.items():
        column = table.columns[name]
        if value is not None and isinstance(column.type, DateTime):
            value = datetime.fromisoformat(value)
        elif value is not None and isinstance(column.type, Uuid):
            value = UUID(value)
        elif value is not None and isinstance(column.type, SAEnum) and column.type.enum_class:
            value = column.type.enum_class(value)
        out[name] = value
    return out


async def export_recorded(sessions: async_sessionmaker[AsyncSession]) -> dict[str, Any]:
    async with sessions() as s:
        evals = (
            (await s.execute(select(EvalRun).where(EvalRun.provider.in_(RECORDED_PROVIDERS))))
            .scalars()
            .all()
        )
        eval_ids = [e.id for e in evals]
        runs = (
            (
                await s.execute(
                    select(Run).where(
                        Run.input["source"].astext == "fixture",  # never real repositories
                        Run.input["provider"].astext.in_(RECORDED_PROVIDERS),
                        or_(Run.eval_run_id.is_(None), Run.eval_run_id.in_(eval_ids)),
                    )
                )
            )
            .scalars()
            .all()
        )
        run_ids = [r.id for r in runs]
        events = (
            (await s.execute(select(RunEvent).where(RunEvent.run_id.in_(run_ids)))).scalars().all()
        )
        findings = (
            (await s.execute(select(Finding).where(Finding.run_id.in_(run_ids)))).scalars().all()
        )

    def rows(objs: Any, table: Table, drop: tuple[str, ...] = ()) -> list[dict[str, Any]]:
        return [
            {c.name: _encode(getattr(o, c.key)) for c in table.columns if c.name not in drop}
            for o in objs
        ]

    # Workspace and author are local to the database the runs came from; the seed sets them.
    return {
        "format": FORMAT,
        "eval_runs": rows(evals, TABLES[0], ("workspace_id", "created_by")),
        "runs": rows(runs, TABLES[1], ("workspace_id",)),
        "run_events": rows(events, TABLES[2], ("id",)),
        "findings": rows(findings, TABLES[3]),
    }


async def seed_recorded(sessions: async_sessionmaker[AsyncSession], data: dict[str, Any]) -> int:
    """Insert recorded rows into the local workspace. Rows already present are skipped, so
    running it on every start is safe. Returns the number of runs inserted."""
    if data.get("format") != FORMAT:
        raise ValueError(f"unsupported recorded-runs format: {data.get('format')!r}")
    workspace_id = await ensure_local_workspace(sessions)
    inserted = 0
    async with sessions.begin() as s:
        for row in data["eval_runs"]:
            values = _decode(TABLES[0], row) | {"workspace_id": workspace_id}
            await s.execute(insert(TABLES[0]).values(**values).on_conflict_do_nothing())
        for row in data["runs"]:
            values = _decode(TABLES[1], row) | {"workspace_id": workspace_id}
            values["input"] = {**values["input"], "recorded": True}
            result = await s.execute(
                insert(TABLES[1]).values(**values).on_conflict_do_nothing().returning(Run.id)
            )
            inserted += len(result.all())
        for row in data["run_events"]:
            stmt = insert(TABLES[2]).values(**_decode(TABLES[2], row))
            await s.execute(stmt.on_conflict_do_nothing(index_elements=["run_id", "seq"]))
        for row in data["findings"]:
            await s.execute(
                insert(TABLES[3]).values(**_decode(TABLES[3], row)).on_conflict_do_nothing()
            )
    return inserted


def _sessions(settings: Settings) -> async_sessionmaker[AsyncSession]:
    return make_sessionmaker(make_engine(str(settings.database_url)))


def export_main() -> None:
    settings = get_settings()
    out: Path = settings.demo_seed_file
    data = asyncio.run(export_recorded(_sessions(settings)))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"exported {len(data['runs'])} runs, {len(data['eval_runs'])} evaluations to {out}")


def seed_main() -> None:
    settings = get_settings()
    path: Path = settings.demo_seed_file
    if not path.is_file():
        print(f"no recorded runs at {path}; nothing to seed")
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    n = asyncio.run(seed_recorded(_sessions(settings), data))
    print(f"seeded {n} recorded runs (already present ones skipped)")
    sys.stdout.flush()
