"""Pure unit tests: the run lifecycle rules, independent of any database."""

import itertools

import pytest

from devpilot.runs.domain import (
    TERMINAL,
    TRANSITIONS,
    InvalidTransitionError,
    RunStatus,
    can_transition,
    cancel_target,
    ensure_transition,
)


def test_every_status_has_a_transition_entry() -> None:
    assert set(TRANSITIONS) == set(RunStatus)


@pytest.mark.parametrize("terminal", sorted(TERMINAL))
def test_terminal_states_are_final(terminal: RunStatus) -> None:
    assert all(not can_transition(terminal, target) for target in RunStatus)


def test_every_non_terminal_state_can_reach_a_terminal_state() -> None:
    # Guards against adding a state that can get stuck forever.
    for start in set(RunStatus) - TERMINAL:
        seen, frontier = {start}, [start]
        while frontier:
            for nxt in TRANSITIONS[frontier.pop()]:
                if nxt not in seen:
                    seen.add(nxt)
                    frontier.append(nxt)
        assert seen & TERMINAL, f"{start} cannot reach a terminal state"


def test_a_run_cannot_skip_execution_and_succeed() -> None:
    with pytest.raises(InvalidTransitionError):
        ensure_transition(RunStatus.QUEUED, RunStatus.SUCCEEDED)


def test_no_self_transitions() -> None:
    assert all(not can_transition(s, s) for s in RunStatus)


def test_only_listed_edges_are_allowed() -> None:
    for a, b in itertools.product(RunStatus, repeat=2):
        assert can_transition(a, b) == (b in TRANSITIONS[a])


def test_cancel_is_immediate_when_queued_and_cooperative_when_running() -> None:
    assert cancel_target(RunStatus.QUEUED) is RunStatus.CANCELLED
    assert cancel_target(RunStatus.RUNNING) is RunStatus.CANCELLING


@pytest.mark.parametrize("status", [RunStatus.CANCELLING, *sorted(TERMINAL)])
def test_cancel_is_rejected_when_already_stopping_or_finished(status: RunStatus) -> None:
    with pytest.raises(InvalidTransitionError):
        cancel_target(status)
