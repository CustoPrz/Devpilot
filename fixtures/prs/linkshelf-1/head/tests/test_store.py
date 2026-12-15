import pytest

from linkshelf.store import LinkStore


def test_create_and_resolve() -> None:
    store = LinkStore()
    store.create("abc", "https://example.com")
    assert store.resolve("abc").url == "https://example.com"


def test_unknown_slug() -> None:
    assert LinkStore().resolve("nope") is None


def test_rejects_other_schemes() -> None:
    with pytest.raises(ValueError):
        LinkStore().create("x", "javascript:alert(1)")


def test_expired_link_does_not_resolve() -> None:
    store = LinkStore()
    store.create("old", "https://example.com", expires_at="2000-01-01T00:00:00+00:00")
    assert store.resolve("old") is None


def test_search_by_url() -> None:
    store = LinkStore()
    store.create("a", "https://example.com/docs")
    store.create("b", "https://other.org")
    assert [link.slug for link in store.search("example")] == ["a"]
