"""Deterministic checks on model findings. Code decides validity, not the model."""

from dataclasses import dataclass
from enum import StrEnum

from devpilot.agents.code_review.schema import FindingIn
from devpilot.sources.models import PullRequestSnapshot


class DropReason(StrEnum):
    """Stable codes, stored as-is: the UI localises them and evals can count them."""

    NOT_CHANGED = "not_changed"
    EXCLUDED = "excluded"
    OUTSIDE_HUNK = "outside_hunk"
    DUPLICATE = "duplicate"


@dataclass(frozen=True)
class DroppedFinding:
    finding: FindingIn
    reason: DropReason


def validate_findings(
    snapshot: PullRequestSnapshot, findings: list[FindingIn]
) -> tuple[list[FindingIn], list[DroppedFinding]]:
    kept: list[FindingIn] = []
    dropped: list[DroppedFinding] = []
    seen: set[tuple[str, int, str]] = set()
    for f in findings:
        file = snapshot.file(f.file)
        if file is None:
            dropped.append(DroppedFinding(f, DropReason.NOT_CHANGED))
        elif file.excluded:
            dropped.append(DroppedFinding(f, DropReason.EXCLUDED))
        elif f.line not in file.commentable_lines():
            dropped.append(DroppedFinding(f, DropReason.OUTSIDE_HUNK))
        elif (key := (f.file, f.line, f.title.casefold())) in seen:
            dropped.append(DroppedFinding(f, DropReason.DUPLICATE))
        else:
            seen.add(key)
            kept.append(f)
    return kept, dropped
