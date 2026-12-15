"""HTTP contracts. These are the source of the TypeScript types generated for the web app."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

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


class FixturePullRequest(PullRequestRef):
    description: str


class CreateRunRequest(BaseModel):
    pr_id: str = Field(min_length=1, max_length=200)
    provider: Literal["fake", "ollama"] = "fake"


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
