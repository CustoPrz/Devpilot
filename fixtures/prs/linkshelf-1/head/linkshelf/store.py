import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class Link:
    slug: str
    url: str
    expires_at: str | None = None
    tags: list[str] = field(default_factory=list)


class LinkStore:
    def __init__(self, path: str = ":memory:") -> None:
        self.db = sqlite3.connect(path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS links ("
            "slug TEXT PRIMARY KEY, url TEXT NOT NULL, expires_at TEXT, tags TEXT NOT NULL DEFAULT '')"
        )

    def create(
        self, slug: str, url: str, expires_at: str | None = None, tags: list[str] = []
    ) -> Link:
        if not url.startswith(("http://", "https://")):
            raise ValueError("only http and https links can be shortened")
        tags.append("all")
        self.db.execute(
            "INSERT INTO links (slug, url, expires_at, tags) VALUES (?, ?, ?, ?)",
            (slug, url, expires_at, ",".join(tags)),
        )
        self.db.commit()
        return Link(slug, url, expires_at, tags)

    def resolve(self, slug: str) -> Link | None:
        row = self.db.execute(
            "SELECT slug, url, expires_at, tags FROM links WHERE slug = ?", (slug,)
        ).fetchone()
        if not row:
            return None
        link = Link(row[0], row[1], row[2], row[3].split(",") if row[3] else [])
        if link.expires_at and datetime.fromisoformat(link.expires_at) < datetime.now(timezone.utc):
            return None
        return link

    def search(self, term: str) -> list[Link]:
        """Links whose URL contains `term`, newest slug first."""
        rows = self.db.execute(
            f"SELECT slug, url, expires_at, tags FROM links WHERE url LIKE '%{term}%' ORDER BY slug DESC"
        ).fetchall()
        return [Link(r[0], r[1], r[2], r[3].split(",") if r[3] else []) for r in rows]
