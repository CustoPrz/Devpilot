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
