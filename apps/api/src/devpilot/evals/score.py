"""Deterministic scoring of review findings against an answer key (ADR-0012).

No model is involved: a kept finding matches an issue when it names the same file and a line
inside the issue's range. Matching is one-to-one, in finding order, so one finding cannot
claim two issues and two findings on the same issue count it once.
"""

from dataclasses import dataclass, field

from devpilot.evals.cases import EvalCase


@dataclass(frozen=True)
class Located:
    """The part of a kept finding that scoring looks at."""

    ordinal: int
    file: str
    line: int


@dataclass
class CaseScore:
    found: dict[str, int] = field(default_factory=dict)  # expected issue id -> finding ordinal
    missed: list[str] = field(default_factory=list)
    acceptable: dict[str, int] = field(default_factory=dict)
    unexpected: list[int] = field(default_factory=list)  # finding ordinals


def score_case(case: EvalCase, kept: list[Located]) -> CaseScore:
    score = CaseScore()
    open_expected = list(case.expected)
    open_acceptable = list(case.acceptable)
    for f in kept:
        hit = next((i for i in open_expected if i.covers(f.file, f.line)), None)
        if hit is not None:
            open_expected.remove(hit)
            score.found[hit.id] = f.ordinal
            continue
        ok = next((i for i in open_acceptable if i.covers(f.file, f.line)), None)
        if ok is not None:
            open_acceptable.remove(ok)
            score.acceptable[ok.id] = f.ordinal
            continue
        score.unexpected.append(f.ordinal)
    score.missed = [i.id for i in open_expected]
    return score
