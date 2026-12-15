"""How agents report what they do. The agent never touches the database directly.

Every step (system work, model call, tool call) is recorded with its inputs, outputs, duration
and usage. This is the verifiable record the Run Inspector shows; it never claims to show a
model's private reasoning.
"""

import time
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from devpilot.llm.types import Usage

StepKind = Literal["system", "model", "tool"]


class RunCancelledError(Exception):
    """Raised at a step boundary when the user asked to cancel."""


@dataclass
class StepHandle:
    output: dict[str, Any] = field(default_factory=dict)
    usage: Usage | None = None


class Recorder(Protocol):
    def step(
        self, kind: StepKind, name: str, input: dict[str, Any]
    ) -> AbstractAsyncContextManager[StepHandle]: ...

    async def check_cancelled(self) -> None: ...


@dataclass
class RecordedStep:
    kind: StepKind
    name: str
    input: dict[str, Any]
    output: dict[str, Any]
    usage: Usage | None
    error: str | None
    duration_ms: int


class MemoryRecorder:
    """In-memory recorder for unit tests and offline evaluation."""

    def __init__(self, cancel_after_steps: int | None = None) -> None:
        self.steps: list[RecordedStep] = []
        self._cancel_after = cancel_after_steps

    @asynccontextmanager
    async def step(
        self, kind: StepKind, name: str, input: dict[str, Any]
    ) -> AsyncIterator[StepHandle]:
        handle, start, error = StepHandle(), time.perf_counter(), None
        try:
            yield handle
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            self.steps.append(
                RecordedStep(
                    kind,
                    name,
                    input,
                    handle.output,
                    handle.usage,
                    error,
                    round((time.perf_counter() - start) * 1000),
                )
            )

    async def check_cancelled(self) -> None:
        if self._cancel_after is not None and len(self.steps) >= self._cancel_after:
            raise RunCancelledError
