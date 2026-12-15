"""GitHub as a pull request source: lists repositories and pull requests, and takes snapshots.

A snapshot is pinned to the head commit it read, so a run can be audited later even if the
pull request moves on. Limits keep a huge pull request from overrunning the model's context or
the worker's memory; files past a limit are listed as skipped, never silently dropped.
"""

import asyncio
from typing import Any
from urllib.parse import quote

from pydantic import BaseModel

from devpilot.github.client import GitHubApp, check_repo_name
from devpilot.sources.diff import parse_patch
from devpilot.sources.exclusions import matching_rule
from devpilot.sources.models import ChangedFile, FileStatus, PullRequestMeta, PullRequestSnapshot

MAX_FILES = 100
MAX_FILE_BYTES = 200_000
MAX_TOTAL_BYTES = 2_000_000
CONCURRENT_FETCHES = 6

# Stable codes the UI localises, in the same field as policy exclusions.
SKIP_NO_TEXT_DIFF = "no-text-diff"  # binary, or too large for GitHub to return a patch
SKIP_FILE_LIMIT = "file-limit"

_STATUS: dict[str, FileStatus] = {
    "added": "added",
    "removed": "deleted",
    "modified": "modified",
    "renamed": "modified",
    "copied": "modified",
    "changed": "modified",
}


class RepoInfo(BaseModel):
    installation_id: int
    full_name: str
    private: bool


def pr_meta(repo: str, pr: dict[str, Any]) -> PullRequestMeta:
    return PullRequestMeta(
        id=f"{repo}#{pr['number']}",
        repo=repo,
        number=int(pr["number"]),
        title=str(pr.get("title") or ""),
        author=str((pr.get("user") or {}).get("login") or ""),
        base_ref=str(pr["base"]["ref"]),
        head_ref=str(pr["head"]["ref"]),
        base_sha=str(pr["base"]["sha"]),
        head_sha=str(pr["head"]["sha"]),
        description=str(pr.get("body") or ""),
        url=pr.get("html_url"),
    )


class GitHubSource:
    def __init__(self, app: GitHubApp) -> None:
        self.app = app

    async def list_repos(self, installation_id: int) -> list[RepoInfo]:
        repos = await self.app.get_paginated(
            installation_id, "/installation/repositories", key="repositories"
        )
        return [
            RepoInfo(
                installation_id=installation_id,
                full_name=str(r["full_name"]),
                private=bool(r.get("private")),
            )
            for r in repos
        ]

    async def list_pulls(self, installation_id: int, repo: str) -> list[PullRequestMeta]:
        check_repo_name(repo)
        response = await self.app.get(
            installation_id,
            f"/repos/{repo}/pulls",
            params={"state": "open", "per_page": 50, "sort": "updated", "direction": "desc"},
        )
        return [pr_meta(repo, pr) for pr in response.json()]

    async def pull(self, installation_id: int, repo: str, number: int) -> PullRequestMeta:
        check_repo_name(repo)
        response = await self.app.get(installation_id, f"/repos/{repo}/pulls/{int(number)}")
        return pr_meta(repo, response.json())

    async def snapshot(self, installation_id: int, repo: str, number: int) -> PullRequestSnapshot:
        meta = await self.pull(installation_id, repo, number)
        raw_files = await self.app.get_paginated(
            installation_id, f"/repos/{repo}/pulls/{int(number)}/files"
        )

        files: list[ChangedFile] = []
        to_fetch: list[str] = []
        for i, f in enumerate(raw_files):
            path = str(f["filename"])
            status = _STATUS.get(str(f.get("status")), "modified")
            additions, deletions = int(f.get("additions", 0)), int(f.get("deletions", 0))
            rule = matching_rule(path)
            if rule is None and i >= MAX_FILES:
                rule = SKIP_FILE_LIMIT
            patch = f.get("patch")
            if rule is None and not patch:
                rule = SKIP_NO_TEXT_DIFF
            if rule is not None:
                # Excluded or skipped: no content is kept, only the fact that it changed.
                files.append(
                    ChangedFile(
                        path=path,
                        status=status,
                        additions=0 if matching_rule(path) else additions,
                        deletions=0 if matching_rule(path) else deletions,
                        excluded=True,
                        exclusion_rule=rule,
                    )
                )
                continue
            files.append(
                ChangedFile(
                    path=path,
                    status=status,
                    additions=additions,
                    deletions=deletions,
                    hunks=parse_patch(str(patch)),
                )
            )
            if status != "deleted":
                to_fetch.append(path)

        contents = await self._head_contents(installation_id, repo, meta.head_sha, to_fetch)
        return PullRequestSnapshot(source="github", pr=meta, files=files, head_contents=contents)

    async def _head_contents(
        self, installation_id: int, repo: str, sha: str, paths: list[str]
    ) -> dict[str, str]:
        gate = asyncio.Semaphore(CONCURRENT_FETCHES)

        async def fetch(path: str) -> tuple[str, str | None]:
            async with gate:
                response = await self.app.get(
                    installation_id,
                    f"/repos/{repo}/contents/{quote(path, safe='/')}",
                    params={"ref": sha},
                    accept="application/vnd.github.raw+json",
                )
            data = response.content
            if len(data) > MAX_FILE_BYTES:
                return path, None
            try:
                return path, data.decode("utf-8")
            except UnicodeDecodeError:
                return path, None  # binary: the diff is all the model gets

        results = await asyncio.gather(*(fetch(p) for p in paths))
        contents: dict[str, str] = {}
        total = 0
        for path, text in results:
            if text is None or total + len(text) > MAX_TOTAL_BYTES:
                continue
            contents[path] = text
            total += len(text)
        return contents
