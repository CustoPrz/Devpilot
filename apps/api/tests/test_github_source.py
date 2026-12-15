"""GitHub client and source against the in-memory GitHub: credentials, limits, snapshot."""

import pytest
from github_fake import API, APP_ID, FakeGitHub, make_private_key, sample_pr

from devpilot.github.client import GitHubApp, GitHubNotFoundError, check_repo_name
from devpilot.github.source import SKIP_NO_TEXT_DIFF, GitHubSource
from devpilot.sources.diff import parse_patch

INSTALLATION = 11
REPO = "octo/service"


@pytest.fixture(scope="module")
def key() -> str:
    return make_private_key()


@pytest.fixture
def github(key: str) -> FakeGitHub:
    fake = FakeGitHub(private_key_pem=key)
    fake.installations[INSTALLATION] = {"account": "octo", "repos": {REPO: {7: sample_pr()}}}
    fake.installations[12] = {"account": "other", "repos": {"other/secret": {}}}
    return fake


@pytest.fixture
def source(github: FakeGitHub, key: str) -> GitHubSource:
    return GitHubSource(GitHubApp(APP_ID, key, api_url=API, transport=github.transport()))


def test_parse_patch_keeps_line_numbers_and_ignores_no_newline_markers() -> None:
    patch = (
        "@@ -10,3 +10,4 @@ def f():\n     a = 1\n-    b = 2\n+    b = 3\n+    c = 4\n"
        "     return a\n\\ No newline at end of file"
    )
    (hunk,) = parse_patch(patch)
    assert [(ln.kind, ln.old_no, ln.new_no) for ln in hunk.lines] == [
        (" ", 10, 10),
        ("-", 11, None),
        ("+", None, 11),
        ("+", None, 12),
        (" ", 12, 13),
    ]


@pytest.mark.parametrize("bad", ["../etc", "octo/../x", "octo", "octo/svc/extra", "a b/c"])
def test_repo_names_that_could_escape_the_url_path_are_refused(bad: str) -> None:
    with pytest.raises(ValueError, match="owner/name"):
        check_repo_name(bad)


async def test_installation_tokens_are_read_only_and_cached(
    source: GitHubSource, github: FakeGitHub
) -> None:
    await source.list_repos(INSTALLATION)
    await source.list_pulls(INSTALLATION, REPO)

    # One token for both calls, requested with read-only permissions only.
    assert github.token_requests == [
        {"permissions": {"contents": "read", "pull_requests": "read", "metadata": "read"}}
    ]


async def test_an_installation_cannot_reach_another_installations_repository(
    source: GitHubSource,
) -> None:
    with pytest.raises(GitHubNotFoundError):
        await source.snapshot(INSTALLATION, "other/secret", 1)


async def test_snapshot_maps_files_and_keeps_no_content_for_excluded_or_binary_files(
    source: GitHubSource,
) -> None:
    snap = await source.snapshot(INSTALLATION, REPO, 7)

    assert snap.source == "github"
    assert snap.pr.id == "octo/service#7"
    assert snap.pr.head_sha == "headsha1"
    assert snap.pr.url == "https://github.test/octo/service/pull/7"
    by_path = {f.path: f for f in snap.files}

    client = by_path["src/client.py"]
    assert client.commentable_lines() == {1, 2, 3, 4}
    assert not client.excluded

    secret = by_path["config/.env.production"]
    assert (secret.excluded, secret.exclusion_rule, secret.hunks) == (True, ".env.*", [])
    assert (secret.additions, secret.deletions) == (0, 0)

    binary = by_path["assets/logo.png"]
    assert (binary.excluded, binary.exclusion_rule) == (True, SKIP_NO_TEXT_DIFF)

    assert by_path["src/old.py"].status == "deleted"
    # Head content only for reviewable, existing files: never the secret, never deleted files.
    assert set(snap.head_contents) == {"src/client.py"}
