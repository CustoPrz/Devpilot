"""Run lifecycle: an explicit, pure state machine.

A run is one execution of an agent version against an input (e.g. a pull request snapshot).
"Waiting for approval" is deliberately NOT a run state: a run ends when it has produced its
proposals; whether those proposals are approved is tracked by the approvals module. Keeping
the two apart means a run's outcome never changes after it finishes.
"""

from enum import StrEnum


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    CANCELLING = "cancelling"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL: frozenset[RunStatus] = frozenset(
    {RunStatus.SUCCEEDED, RunStatus.FAILED, RunStatus.CANCELLED}
)

# Every allowed edge. Anything not listed is a bug, not a corner case.
TRANSITIONS: dict[RunStatus, frozenset[RunStatus]] = {
    RunStatus.QUEUED: frozenset({RunStatus.RUNNING, RunStatus.CANCELLED}),
    RunStatus.RUNNING: frozenset(
        {
            RunStatus.SUCCEEDED,
            RunStatus.FAILED,
            RunStatus.CANCELLING,
            RunStatus.QUEUED,  # transient failure or lost lease: retried by the queue
        }
    ),
    # Cancellation is cooperative: the worker notices between steps and finishes the run.
    RunStatus.CANCELLING: frozenset({RunStatus.CANCELLED}),
    RunStatus.SUCCEEDED: frozenset(),
    RunStatus.FAILED: frozenset(),
    RunStatus.CANCELLED: frozenset(),
}


class InvalidTransitionError(Exception):
    def __init__(self, current: RunStatus, target: RunStatus) -> None:
        super().__init__(f"Run cannot go from {current} to {target}")
        self.current = current
        self.target = target


def can_transition(current: RunStatus, target: RunStatus) -> bool:
    return target in TRANSITIONS[current]


def ensure_transition(current: RunStatus, target: RunStatus) -> None:
    if not can_transition(current, target):
        raise InvalidTransitionError(current, target)


def cancel_target(current: RunStatus) -> RunStatus:
    """What a cancel request does depends on where the run is."""
    if current is RunStatus.QUEUED:
        return RunStatus.CANCELLED  # nothing started: cancel immediately
    if current is RunStatus.RUNNING:
        return RunStatus.CANCELLING  # ask the worker to stop at the next step boundary
    raise InvalidTransitionError(current, RunStatus.CANCELLED)
