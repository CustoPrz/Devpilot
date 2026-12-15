import sqlite3
from dataclasses import dataclass


@dataclass
class Link:
    slug: str
    url: str


class LinkStore:
    def __init__(self, path: str = ":memory:") -> None:
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS links (slug TEXT PRIMARY KEY, url TEXT NOT NULL)")

    def create(self, slug: str, url: str) -> Link:
        if not url.startswith(("http://", "https://")):
            raise ValueError("only http and https links can be shortened")
        self.db.execute("INSERT INTO links (slug, url) VALUES (?, ?)", (slug, url))
        self.db.commit()
        return Link(slug, url)

    def resolve(self, slug: str) -> Link | None:
        row = self.db.execute("SELECT slug, url FROM links WHERE slug = ?", (slug,)).fetchone()
        return Link(*row) if row else None
