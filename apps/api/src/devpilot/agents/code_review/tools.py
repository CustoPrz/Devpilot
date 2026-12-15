"""Read-only tools over a pull request snapshot (ADR-0006).

No network, no shell and no filesystem: tools can only see the snapshot, and excluded files are
refused. Content returned to the model is wrapped and labelled as untrusted data.
"""

import json
from typing import Any

from devpilot.agents.code_review.schema import ReviewSubmission
from devpilot.llm.types import ToolSpec
from devpilot.sources.diff import render_hunks
from devpilot.sources.models import PullRequestSnapshot

MAX_SEARCH_RESULTS = 20
SUBMIT = "submit_review"


def untrusted(text: str) -> str:
    return f"<untrusted_repository_content>\n{text}\n</untrusted_repository_content>"


class ToolInputError(Exception):
    pass


class ReviewTools:
    def __init__(self, snapshot: PullRequestSnapshot) -> None:
        self.snapshot = snapshot

    @staticmethod
    def specs() -> list[ToolSpec]:
        path = {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
            "additionalProperties": False,
        }
        return [
            ToolSpec(
                name="list_changed_files",
                description="List the files changed by the pull request.",
                input_schema={"type": "object", "properties": {}, "additionalProperties": False},
            ),
            ToolSpec(
                name="get_file_diff",
                description="Diff of one changed file. Each line starts with its line "
                "number in the new version; only those lines can be commented.",
                input_schema=path,
            ),
            ToolSpec(
                name="read_file",
                description="Full content of a file at the pull request's head commit.",
                input_schema=path,
            ),
            ToolSpec(
                name="search_repo",
                description="Find lines containing a literal string in the head commit.",
                input_schema={
                    "type": "object",
                    "properties": {"query": {"type": "string", "minLength": 2}},
                    "required": ["query"],
                    "additionalProperties": False,
                },
            ),
            ToolSpec(
                name=SUBMIT,
                description="Submit the final review. Call exactly once, at the end.",
                input_schema=ReviewSubmission.model_json_schema(),
            ),
        ]

    def run(self, name: str, args: dict[str, Any]) -> str:
        handler = {
            "list_changed_files": self._list,
            "get_file_diff": self._diff,
            "read_file": self._read,
            "search_repo": self._search,
        }.get(name)
        if handler is None:
            raise ToolInputError(f"Unknown tool {name!r}")
        return handler(args)

    def _list(self, args: dict[str, Any]) -> str:
        rows = [
            {
                "path": f.path,
                "status": f.status,
                "additions": f.additions,
                "deletions": f.deletions,
                "excluded": f.excluded,
            }
            for f in self.snapshot.files
        ]
        return json.dumps(rows)

    def _diff(self, args: dict[str, Any]) -> str:
        file = self.snapshot.file(_str_arg(args, "path"))
        if file is None:
            raise ToolInputError("That file is not part of this pull request.")
        if file.excluded:
            raise ToolInputError("That file is excluded by policy; its content is unavailable.")
        return untrusted(render_hunks(file.hunks))

    def _read(self, args: dict[str, Any]) -> str:
        path = _str_arg(args, "path")
        content = self.snapshot.head_contents.get(path)
        if content is None:
            raise ToolInputError("File not found or excluded by policy.")
        numbered = "\n".join(f"{i:>4} {line}" for i, line in enumerate(content.splitlines(), 1))
        return untrusted(numbered)

    def _search(self, args: dict[str, Any]) -> str:
        query = _str_arg(args, "query")
        hits = [
            f"{path}:{i}: {line.strip()}"
            for path, content in sorted(self.snapshot.head_contents.items())
            for i, line in enumerate(content.splitlines(), 1)
            if query in line
        ]
        return untrusted("\n".join(hits[:MAX_SEARCH_RESULTS]) or "No matches.")


def _str_arg(args: dict[str, Any], key: str) -> str:
    value = args.get(key)
    if not isinstance(value, str) or not value:
        raise ToolInputError(f"Argument {key!r} must be a non-empty string.")
    return value
