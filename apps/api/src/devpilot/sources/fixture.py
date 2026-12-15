"""Fixture source: pull requests stored as base/ and head/ trees on disk (Slice 1, tests, demo).

The GitHub source (Slice 2) will produce the same PullRequestSnapshot.
"""

import json
from pathlib import Path

from devpilot.sources.diff import compute_hunks
from devpilot.sources.exclusions import matching_rule
from devpilot.sources.models import ChangedFile, FileStatus, PullRequestMeta, PullRequestSnapshot


class UnknownPullRequestError(Exception):
    pass


class FixtureSource:
    def __init__(self, root: Path) -> None:
        self.root = root

    def list(self) -> list[PullRequestMeta]:
        if not self.root.is_dir():
            return []
        metas = [
            PullRequestMeta.model_validate_json((d / "pr.json").read_text(encoding="utf-8"))
            for d in sorted(self.root.iterdir())
            if (d / "pr.json").is_file()
        ]
        return metas

    def snapshot(self, pr_id: str) -> PullRequestSnapshot:
        folder = self.root / pr_id
        # Reject anything that is not a direct child folder (no path traversal via pr_id).
        if folder.parent.resolve() != self.root.resolve() or not (folder / "pr.json").is_file():
            raise UnknownPullRequestError(pr_id)
        meta = PullRequestMeta.model_validate(
            json.loads((folder / "pr.json").read_text(encoding="utf-8"))
        )
        base, head = _read_tree(folder / "base"), _read_tree(folder / "head")

        files: list[ChangedFile] = []
        contents: dict[str, str] = {}
        for path in sorted(base.keys() | head.keys()):
            old, new = base.get(path), head.get(path)
            if old == new:
                continue
            status: FileStatus = (
                "added" if old is None else "deleted" if new is None else "modified"
            )
            rule = matching_rule(path)
            if rule is not None:
                files.append(
                    ChangedFile(
                        path=path,
                        status=status,
                        additions=0,
                        deletions=0,
                        excluded=True,
                        exclusion_rule=rule,
                    )
                )
                continue
            hunks = compute_hunks(old or "", new or "")
            files.append(
                ChangedFile(
                    path=path,
                    status=status,
                    additions=sum(1 for h in hunks for ln in h.lines if ln.kind == "+"),
                    deletions=sum(1 for h in hunks for ln in h.lines if ln.kind == "-"),
                    hunks=hunks,
                )
            )
        for path, text in head.items():
            if matching_rule(path) is None:
                contents[path] = text
        return PullRequestSnapshot(source="fixture", pr=meta, files=files, head_contents=contents)


def _read_tree(root: Path) -> dict[str, str]:
    if not root.is_dir():
        return {}
    return {
        p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
        for p in root.rglob("*")
        if p.is_file()
    }
