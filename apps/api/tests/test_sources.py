"""Fixture source, diff computation and exclusion policy."""

import pytest

from devpilot.config import get_settings
from devpilot.sources.diff import compute_hunks
from devpilot.sources.exclusions import matching_rule
from devpilot.sources.fixture import FixtureSource, UnknownPullRequestError


@pytest.fixture
def source() -> FixtureSource:
    return FixtureSource(get_settings().fixtures_dir)


def test_hunk_line_numbers_match_the_new_file() -> None:
    old = "a\nb\nc\nd\ne\nf\ng\n"
    new = "a\nb\nc\nX\nd\ne\nf\ng\n"
    [hunk] = compute_hunks(old, new)
    added = [ln for ln in hunk.lines if ln.kind == "+"]
    assert [(ln.new_no, ln.text) for ln in added] == [(4, "X")]
    assert new.splitlines()[added[0].new_no - 1] == "X"  # type: ignore[operator]


def test_added_file_starts_at_line_one() -> None:
    [hunk] = compute_hunks("", "one\ntwo\n")
    assert [ln.new_no for ln in hunk.lines] == [1, 2]


def test_snapshot_lists_changed_files_and_skips_unchanged(source: FixtureSource) -> None:
    snap = source.snapshot("payments-api-87")
    paths = {f.path: f.status for f in snap.files}
    assert paths == {
        "app/main.py": "modified",
        "app/webhooks/ratelimit.py": "added",
        "deploy/.env.staging": "added",
        "tests/test_webhooks.py": "modified",
    }
    assert "app/webhooks/handlers.py" not in paths  # identical in base and head


def test_excluded_file_has_no_content_anywhere(source: FixtureSource) -> None:
    snap = source.snapshot("payments-api-87")
    env = snap.file("deploy/.env.staging")
    assert env is not None
    assert env.excluded
    assert env.hunks == []
    assert "deploy/.env.staging" not in snap.head_contents
    assert "fixture-not-a-real-secret" not in snap.model_dump_json()


def test_commentable_lines_are_head_side_lines_inside_hunks(source: FixtureSource) -> None:
    main = source.snapshot("payments-api-87").file("app/main.py")
    assert main is not None
    lines = main.commentable_lines()
    assert 13 in lines  # the new 429 branch
    assert 214 not in lines


@pytest.mark.parametrize("bad", ["../payments-api-87", "payments-api-87/head", "nope", ""])
def test_unknown_or_traversing_ids_are_rejected(source: FixtureSource, bad: str) -> None:
    with pytest.raises(UnknownPullRequestError):
        source.snapshot(bad)


@pytest.mark.parametrize(
    ("path", "excluded"),
    [
        (".env", True),
        ("deploy/.env.production", True),
        ("keys/server.pem", True),
        ("config/secrets.yaml", True),
        ("app/env.py", False),
        ("docs/environment.md", False),
    ],
)
def test_exclusion_rules(path: str, excluded: bool) -> None:
    assert (matching_rule(path) is not None) is excluded
