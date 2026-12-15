"""Users and their browser sessions."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from devpilot.db import Base, Timestamps, UUIDPk


class User(UUIDPk, Timestamps, Base):
    """A person who signed in with GitHub. No GitHub token is stored for them (ADR-0010)."""

    __tablename__ = "users"
    github_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    login: Mapped[str] = mapped_column(String(100))
    name: Mapped[str | None] = mapped_column(String(255))
    avatar_url: Mapped[str | None] = mapped_column(String(500))


class UserSession(Base):
    """A signed-in browser. Only the SHA-256 of the cookie token is stored, so a database
    leak does not leak usable sessions."""

    __tablename__ = "user_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
