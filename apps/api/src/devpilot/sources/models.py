"""Provider-neutral pull request snapshot.

A snapshot is everything a review run is allowed to see, captured once at the start of the run
and stored with it. Re-reading the source later could return different content, which would make
the run impossible to audit or reproduce.
"""

from typing import Literal

from pydantic import BaseModel

LineKind = Literal[" ", "+", "-"]
FileStatus = Literal["added", "modified", "deleted"]


class DiffLine(BaseModel):
    kind: LineKind
    old_no: int | None
    new_no: int | None
    text: str


class Hunk(BaseModel):
    old_start: int
    old_len: int
    new_start: int
    new_len: int
    lines: list[DiffLine]


class ChangedFile(BaseModel):
    path: str
    status: FileStatus
    additions: int
    deletions: int
    excluded: bool = False
    exclusion_rule: str | None = None
    hunks: list[Hunk] = []  # empty when excluded: excluded content is never stored

    def commentable_lines(self) -> set[int]:
        """Lines on the head side that are inside a hunk; the only valid comment anchors."""
        return {
            line.new_no
            for hunk in self.hunks
            for line in hunk.lines
            if line.kind != "-" and line.new_no is not None
        }


class PullRequestMeta(BaseModel):
    id: str
    repo: str
    number: int
    title: str
    author: str
    base_ref: str
    head_ref: str
    base_sha: str
    head_sha: str
    description: str = ""
    url: str | None = None  # link to the pull request on its host; None for samples


class PullRequestSnapshot(BaseModel):
    source: Literal["fixture", "github"]
    pr: PullRequestMeta
    files: list[ChangedFile]
    # Head-side contents of non-excluded files, for read-only tools. Not exposed by the API.
    head_contents: dict[str, str] = {}

    def file(self, path: str) -> ChangedFile | None:
        return next((f for f in self.files if f.path == path), None)
