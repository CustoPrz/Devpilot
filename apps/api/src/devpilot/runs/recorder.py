"""Recorder that writes steps to the run's event log, one short transaction per event.

Events commit immediately so the live view sees progress as it happens.
"""

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from devpilot.agents.recorder import RunCancelledError, StepHandle, StepKind
from devpilot.runs.domain import RunStatus
from devpilot.runs.models import Run
from devpilot.runs.service import append_event

MAX_STR = 2_000


def _clip(value: Any) -> Any:
    """Bound event payload size; events are an audit trail, not a blob store."""
    if isinstance(value, str):
        return value if len(value) <= MAX_STR else value[:MAX_STR] + f"… [{len(value)} chars]"
    if isinstance(value, dict):
        return {k: _clip(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clip(v) for v in value[:50]]
    return value


class DbRecorder:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], run_id: UUID, attempt: int
    ) -> None:
        self._sessions = sessions
        self._run_id = run_id
        self._attempt = attempt
        self._n = 0

    async def emit(self, type_: str, payload: dict[str, Any]) -> None:
        async with self._sessions.begin() as s:
            await append_event(s, self._run_id, type_, _clip(payload))

    @asynccontextmanager
    async def step(
        self, kind: StepKind, name: str, input: dict[str, Any]
    ) -> AsyncIterator[StepHandle]:
        self._n += 1
        step_id = f"{self._attempt}.{self._n}"
        await self.emit(
            "step_started",
            {"step": step_id, "attempt": self._attempt, "kind": kind, "name": name, "input": input},
        )
        handle, start, error = StepHandle(), time.perf_counter(), None
        try:
            yield handle
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            await self.emit(
                "step_finished",
                {
                    "step": step_id,
                    "duration_ms": round((time.perf_counter() - start) * 1000),
                    "output": handle.output,
                    "usage": handle.usage.model_dump() if handle.usage else None,
                    "error": error,
                },
            )

    async def check_cancelled(self) -> None:
        async with self._sessions() as s:
            status = (
                await s.execute(select(Run.status).where(Run.id == self._run_id))
            ).scalar_one()
        if status is RunStatus.CANCELLING:
            raise RunCancelledError
