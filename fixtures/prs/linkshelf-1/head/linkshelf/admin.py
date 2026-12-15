import os

from linkshelf.store import LinkStore


def is_admin(token: str | None) -> bool:
    """Admin calls carry the token from LINKSHELF_ADMIN_TOKEN in the X-Admin-Token header."""
    return token == os.environ.get("LINKSHELF_ADMIN_TOKEN")


def purge(store: LinkStore, token: str | None) -> int:
    """Delete every link. Admin only."""
    if not is_admin(token):
        raise PermissionError("admin token required")
    deleted = store.db.execute("DELETE FROM links").rowcount
    store.db.commit()
    return deleted
