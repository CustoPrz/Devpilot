"""Structured output of the code review agent. Validated before anything is stored or shown."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Severity = Literal["high", "medium", "low"]
Confidence = Literal["high", "medium", "low"]


class FindingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file: str = Field(min_length=1, max_length=500)
    line: int = Field(ge=1)
    severity: Severity
    confidence: Confidence
    title: str = Field(min_length=3, max_length=120)
    body: str = Field(min_length=10, max_length=2000)


class ReviewSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=1000)
    findings: list[FindingIn] = Field(max_length=25)
