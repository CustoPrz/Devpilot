"""HTTP contracts. These are the source of the TypeScript types generated for the web app."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from devpilot.agents.code_review.validate import DropReason
from devpilot.runs.domain import RunStatus
from devpilot.sources.models import ChangedFile


class PullRequestRef(BaseModel):
    id: str
    repo: str
    number: int
    title: str
    author: str
    head_ref: str
    base_ref: str
    url: str | None = None  # the pull request on GitHub; None for samples


class FixturePullRequest(PullRequestRef):
    description: str


class CreateRunRequest(BaseModel):
    """Either a sample pull request (pr_id) or a GitHub one (installation, repo, number)."""

    source: Literal["fixture", "github"] = "fixture"
    pr_id: str | None = Field(default=None, min_length=1, max_length=200)
    installation_id: int | None = Field(default=None, ge=1)
    repo: str | None = Field(default=None, min_length=3, max_length=201)
    number: int | None = Field(default=None, ge=1)
    provider: Literal["fake", "ollama"] = "fake"

    @model_validator(mode="after")
    def _matches_source(self) -> "CreateRunRequest":
        if self.source == "fixture" and not self.pr_id:
            raise ValueError("pr_id is required for a sample pull request.")
        if self.source == "github" and not (self.installation_id and self.repo and self.number):
            raise ValueError("installation_id, repo and number are required for GitHub.")
        return self


class ProviderInfo(BaseModel):
    id: Literal["fake", "ollama"]
    kind: Literal["scripted", "local"]
    model: str
    # ready: usable now. unreachable / model_missing: configured but not usable yet.
    state: Literal["ready", "unreachable", "model_missing"]


class RunSummary(BaseModel):
    id: UUID
    status: RunStatus
    agent: str
    source: Literal["fixture", "github"]
    pr: PullRequestRef
    provider: str | None
    model: str | None
    agent_version: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    duration_ms: int | None
    findings_kept: int
    findings_dropped: int
    error: str | None
    # A real run imported into the public demo from a development machine (demo/recorded.json).
    recorded: bool = False


class StepUsage(BaseModel):
    input_tokens: int
    output_tokens: int
    estimated: bool


class Step(BaseModel):
    id: str
    attempt: int
    kind: Literal["system", "model", "tool"]
    name: str
    state: Literal["running", "done", "failed"]
    input: dict[str, Any]
    output: dict[str, Any]
    usage: StepUsage | None
    error: str | None
    offset_ms: int
    duration_ms: int | None


class FindingOut(BaseModel):
    id: UUID
    status: Literal["kept", "dropped"]
    drop_reason: DropReason | None
    file: str
    line: int
    severity: Literal["high", "medium", "low"]
    confidence: Literal["high", "medium", "low"]
    title: str
    body: str


class RunDetail(RunSummary):
    summary: str | None
    input_tokens: int | None
    output_tokens: int | None
    usage_estimated: bool | None
    attempts: int
    last_event_seq: int
    steps: list[Step]
    files: list[ChangedFile]
    findings: list[FindingOut]


# ---------------------------------------------------------------- Gate (ADR-0011)

ActionStatus = Literal[
    "proposed", "approved", "rejected", "executing", "executed", "failed", "expired"
]


class ReviewComment(BaseModel):
    path: str
    line: int
    side: Literal["RIGHT"]
    body: str


class ReviewPayload(BaseModel):
    """Exactly what GitHub receives."""

    commit_id: str
    event: Literal["COMMENT"]
    body: str
    comments: list[ReviewComment]


class ActionTarget(BaseModel):
    source: Literal["github", "fixture"]
    repo: str | None = None
    number: int | None = None
    pr_id: str | None = None


class ActionEventOut(BaseModel):
    seq: int
    type: str
    actor: str | None  # GitHub login, or None for the system
    detail: dict[str, Any]
    at: datetime


class ActionSummary(BaseModel):
    id: UUID
    run_id: UUID
    kind: Literal["pr_review"]
    status: ActionStatus
    target: ActionTarget
    pr_title: str
    comments: int
    created_at: datetime
    expires_at: datetime
    decided_at: datetime | None
    executed_at: datetime | None
    external_url: str | None
    error_code: str | None


class ActionDetail(ActionSummary):
    payload: ReviewPayload
    payload_sha256: str
    events: list[ActionEventOut]


class CreateActionRequest(BaseModel):
    finding_ids: list[UUID] = Field(min_length=1, max_length=50)


class ApproveActionRequest(BaseModel):
    """The hash of the content the client displayed; it must match the stored one."""

    payload_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


# --- Eval Lab (ADR-0012) -------------------------------------------------------------------


class ExpectedIssueOut(BaseModel):
    id: str
    file: str
    lines: tuple[int, int]
    title: str


class EvalCaseOut(BaseModel):
    id: str
    pr_id: str
    title: str
    expected: list[ExpectedIssueOut]
    acceptable: list[ExpectedIssueOut]


class SuiteOut(BaseModel):
    suite: str
    cases: list[EvalCaseOut]


class CreateEvalRequest(BaseModel):
    provider: Literal["fake", "ollama"] = "fake"


class EvalTotals(BaseModel):
    cases: int
    finished: int
    failed: int
    expected: int
    found: int
    unexpected: int
    acceptable: int
    dropped: int
    input_tokens: int | None
    output_tokens: int | None
    usage_estimated: bool
    duration_ms: int | None


class EvalSummary(BaseModel):
    id: UUID
    suite: str
    status: Literal["running", "finished"]
    provider: str
    model: str | None
    agent_version: str
    created_at: datetime
    totals: EvalTotals
    recorded: bool = False  # imported into the public demo from a real local run


class EvalFindingRef(BaseModel):
    """A kept finding, as scoring saw it."""

    title: str
    file: str
    line: int


class EvalIssueResult(BaseModel):
    issue: ExpectedIssueOut
    finding: EvalFindingRef | None  # None when missed


class EvalCaseResult(BaseModel):
    case_id: str
    title: str
    run_id: UUID
    run_status: RunStatus
    run_error: str | None
    duration_ms: int | None
    expected: list[EvalIssueResult]
    acceptable: list[EvalIssueResult]  # only the acceptable issues that were found
    unexpected: list[EvalFindingRef]
    dropped: int


class EvalDetail(EvalSummary):
    cases: list[EvalCaseResult]
