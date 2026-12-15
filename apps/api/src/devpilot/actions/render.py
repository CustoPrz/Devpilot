"""Deterministic rendering of a review from findings, and the hash approvals bind to.

The model's text appears only inside each finding's title and body, exactly as validated
and shown in the inspector. Everything around it is written by code.
"""

import hashlib
import json
from typing import Any
from uuid import UUID

from devpilot.reviews.models import Finding

MARKER = "<!-- devpilot:action:{id} -->"


def marker(action_id: UUID) -> str:
    return MARKER.format(id=action_id)


def render_review(
    action_id: UUID,
    findings: list[Finding],
    *,
    commit_id: str,
    agent_version: str | None,
    model: str | None,
) -> dict[str, Any]:
    """A GitHub "create review" body: event COMMENT, never APPROVE or REQUEST_CHANGES."""
    ordered = sorted(findings, key=lambda f: (f.file, f.line, f.ordinal))
    footer = f"Proposed by DevPilot's code review agent ({agent_version or 'unknown version'}"
    footer += f", {model})" if model else ")"
    noun = "finding" if len(ordered) == 1 else "findings"
    return {
        "commit_id": commit_id,
        "event": "COMMENT",
        "body": (
            f"DevPilot review of `{commit_id[:7]}`: {len(ordered)} {noun}, approved by a person "
            f"before posting.\n\n{footer}\n\n{marker(action_id)}"
        ),
        "comments": [
            {
                "path": f.file,
                "line": f.line,
                "side": "RIGHT",
                "body": (
                    f"**{f.title}** ({f.severity} severity, {f.confidence} confidence)\n\n{f.body}"
                ),
            }
            for f in ordered
        ],
    }


def payload_hash(target: dict[str, Any], payload: dict[str, Any]) -> str:
    """sha256 over a canonical encoding of everything GitHub will receive, and where."""
    canonical = json.dumps(
        {"target": target, "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode()).hexdigest()
