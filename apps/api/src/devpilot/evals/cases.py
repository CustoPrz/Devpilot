"""Evaluation cases: fixture pull requests with an answer key (evals/<suite>/*.json, ADR-0012)."""

from pathlib import Path

from pydantic import BaseModel, Field, model_validator

SUITE = "code-review"


class ExpectedIssue(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    file: str = Field(min_length=1)
    lines: tuple[int, int]
    title: str

    @model_validator(mode="after")
    def _ordered(self) -> "ExpectedIssue":
        if not 1 <= self.lines[0] <= self.lines[1]:
            raise ValueError(f"{self.id}: lines must be an increasing 1-based range")
        return self

    def covers(self, file: str, line: int) -> bool:
        return file == self.file and self.lines[0] <= line <= self.lines[1]


class EvalCase(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    pr_id: str
    title: str
    expected: list[ExpectedIssue]
    acceptable: list[ExpectedIssue] = []


def load_suite(root: Path, suite: str = SUITE) -> list[EvalCase]:
    """All cases of a suite, ordered by id. A malformed case file fails loudly."""
    folder = root / suite
    if not folder.is_dir():
        return []
    cases = [
        EvalCase.model_validate_json(p.read_text(encoding="utf-8"))
        for p in sorted(folder.glob("*.json"))
    ]
    ids = [c.id for c in cases]
    if len(ids) != len(set(ids)):
        raise ValueError(f"duplicate case ids in suite {suite!r}")
    return cases
