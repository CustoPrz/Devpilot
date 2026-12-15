"""Findings produced by review runs, kept or dropped by deterministic validation."""

from typing import Literal
from uuid import UUID

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from devpilot.db import Base, Timestamps, UUIDPk

FindingStatus = Literal["kept", "dropped"]


class Finding(UUIDPk, Timestamps, Base):
    __tablename__ = "findings"

    run_id: Mapped[UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)  # order the model reported them in
    status: Mapped[str] = mapped_column(String(16))  # FindingStatus
    drop_reason: Mapped[str | None] = mapped_column(Text)
    file: Mapped[str] = mapped_column(String(500))
    line: Mapped[int] = mapped_column(Integer)
    severity: Mapped[str] = mapped_column(String(16))
    confidence: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
