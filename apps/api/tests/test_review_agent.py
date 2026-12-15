"""The agent loop, without a database: tools, budgets, schema and cancellation."""

from typing import Any

import pytest

from devpilot.agents.code_review.agent import AgentConfig, AgentError, agent_version, run_review
from devpilot.agents.code_review.scripts import DEFAULT_SCRIPT, SCRIPTS
from devpilot.agents.code_review.tools import ReviewTools, ToolInputError
from devpilot.agents.code_review.validate import validate_findings
from devpilot.agents.recorder import MemoryRecorder, RunCancelledError
from devpilot.config import get_settings
from devpilot.llm.fake import FAKE_MODEL, FakeProvider, Script
from devpilot.sources.fixture import FixtureSource
from devpilot.sources.models import PullRequestSnapshot

CONFIG = AgentConfig(model=FAKE_MODEL)


@pytest.fixture
def snapshot() -> PullRequestSnapshot:
    return FixtureSource(get_settings().fixtures_dir).snapshot("payments-api-87")


def provider(script: Script | None = None) -> FakeProvider:
    scripts = {"payments-api-87": script} if script is not None else SCRIPTS
    return FakeProvider(scripts, DEFAULT_SCRIPT)


async def test_scripted_review_produces_findings_and_records_every_step(
    snapshot: PullRequestSnapshot,
) -> None:
    rec = MemoryRecorder()
    outcome = await run_review(snapshot, provider(), rec, CONFIG)

    assert len(outcome.submission.findings) == 4
    assert [(s.kind, s.name) for s in rec.steps] == [
        ("model", "Model call"),
        ("tool", "list_changed_files"),
        ("model", "Model call"),
        ("tool", "get_file_diff"),
        ("tool", "get_file_diff"),
        ("model", "Model call"),
        ("tool", "search_repo"),
        ("model", "Model call"),
        ("system", "Validate output schema"),
    ]
    assert outcome.usage.estimated
    assert outcome.usage.input_tokens > 0


async def test_validation_drops_the_finding_outside_the_diff(snapshot: PullRequestSnapshot) -> None:
    outcome = await run_review(snapshot, provider(), MemoryRecorder(), CONFIG)
    kept, dropped = validate_findings(snapshot, outcome.submission.findings)
    assert [(f.file, f.line) for f in kept] == [
        ("app/webhooks/ratelimit.py", 13),
        ("app/webhooks/ratelimit.py", 20),
        ("app/main.py", 13),
    ]
    assert len(dropped) == 1
    assert dropped[0].reason == "outside_hunk"
    assert dropped[0].finding.line == 214


def test_tools_refuse_excluded_files(snapshot: PullRequestSnapshot) -> None:
    tools = ReviewTools(snapshot)
    with pytest.raises(ToolInputError):
        tools.run("get_file_diff", {"path": "deploy/.env.staging"})
    with pytest.raises(ToolInputError):
        tools.run("read_file", {"path": "deploy/.env.staging"})
    assert "not-a-real-secret" not in tools.run("search_repo", {"query": "WEBHOOK_SECRET"})


def test_tool_output_is_marked_untrusted(snapshot: PullRequestSnapshot) -> None:
    out = ReviewTools(snapshot).run("read_file", {"path": "app/main.py"})
    assert out.startswith("<untrusted_repository_content>")


async def test_tool_errors_are_returned_to_the_model_not_raised(
    snapshot: PullRequestSnapshot,
) -> None:
    script: Script = [
        [("read_file", {"path": "deploy/.env.staging"})],
        [("submit_review", {"summary": "ok", "findings": []})],
    ]
    rec = MemoryRecorder()
    await run_review(snapshot, provider(script), rec, CONFIG)
    tool_step = next(s for s in rec.steps if s.kind == "tool")
    assert tool_step.output["is_error"] is True


async def test_invalid_submission_fails_the_run(snapshot: PullRequestSnapshot) -> None:
    bad: dict[str, Any] = {"summary": "x", "findings": [{"file": "a.py", "line": 0}]}
    with pytest.raises(AgentError, match="schema"):
        await run_review(snapshot, provider([[("submit_review", bad)]]), MemoryRecorder(), CONFIG)


async def test_model_that_never_submits_hits_the_iteration_budget(
    snapshot: PullRequestSnapshot,
) -> None:
    loop: Script = [[("list_changed_files", {})]] * 20
    with pytest.raises(AgentError, match="No review submitted within 3"):
        await run_review(
            snapshot,
            provider(loop),
            MemoryRecorder(),
            AgentConfig(model=FAKE_MODEL, max_iterations=3),
        )


async def test_token_budget_is_enforced(snapshot: PullRequestSnapshot) -> None:
    with pytest.raises(AgentError, match="Token budget"):
        await run_review(
            snapshot,
            provider(),
            MemoryRecorder(),
            AgentConfig(model=FAKE_MODEL, max_total_tokens=100),
        )


async def test_cancellation_stops_at_a_step_boundary(snapshot: PullRequestSnapshot) -> None:
    rec = MemoryRecorder(cancel_after_steps=2)
    with pytest.raises(RunCancelledError):
        await run_review(snapshot, provider(), rec, CONFIG)
    assert len(rec.steps) == 2


def test_agent_version_changes_when_behaviour_changes() -> None:
    assert agent_version(CONFIG) == agent_version(AgentConfig(model=FAKE_MODEL))
    assert agent_version(CONFIG) != agent_version(AgentConfig(model=FAKE_MODEL, max_iterations=9))


class _Replay:
    """Plays fixed responses in order; for loop behaviour the scripted provider cannot show."""

    name = "replay"

    def __init__(self, turns: list[list[Any]]) -> None:
        self.turns = turns
        self.requests: list[Any] = []

    async def complete(self, request: Any) -> Any:
        from devpilot.llm.types import LLMResponse, TextBlock, ToolUseBlock, Usage

        self.requests.append(request)
        turn = self.turns[len(self.requests) - 1]
        content: list[Any] = [
            TextBlock(text=t) if isinstance(t, str) else ToolUseBlock(id=f"c{i}", **t)
            for i, t in enumerate(turn)
        ]
        calls = any(isinstance(b, ToolUseBlock) for b in content)
        return LLMResponse(
            model="replay",
            content=content,
            stop_reason="tool_use" if calls else "end_turn",
            usage=Usage(input_tokens=1, output_tokens=1),
        )


GOOD = {"summary": "Fine.", "findings": []}


async def test_schema_errors_go_back_to_the_model_which_can_correct_them(
    snapshot: PullRequestSnapshot,
) -> None:
    bad = {"summary": "x", "findings": [{"file": "a.py", "line": 0}]}
    model = _Replay(
        [
            [{"name": "submit_review", "input": bad}],
            [{"name": "submit_review", "input": GOOD}],
        ]
    )
    rec = MemoryRecorder()
    outcome = await run_review(snapshot, model, rec, CONFIG)

    assert outcome.submission.summary == "Fine."
    feedback = model.requests[1].messages[-1].content[0]
    assert feedback.is_error is True
    assert "findings.0.line" in feedback.content
    validations = [s.output["valid"] for s in rec.steps if s.name == "Validate output schema"]
    assert validations == [False, True]


async def test_a_text_only_answer_gets_one_reminder_then_fails(
    snapshot: PullRequestSnapshot,
) -> None:
    recovered = _Replay([["I reviewed it."], [{"name": "submit_review", "input": GOOD}]])
    outcome = await run_review(snapshot, recovered, MemoryRecorder(), CONFIG)
    assert outcome.submission.findings == []

    stubborn = _Replay([["Looks fine."], ["Still fine."]])
    with pytest.raises(AgentError, match="stopped without submitting"):
        await run_review(snapshot, stubborn, MemoryRecorder(), CONFIG)
