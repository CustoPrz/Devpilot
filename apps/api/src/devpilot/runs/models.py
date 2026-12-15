"""Persistence for runs and their append-only event log."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from devpilot.auth import models as _auth  # noqa: F401  (users table for the owner FK)
from devpilot.db import Base, Timestamps, UUIDPk
from devpilot.evals import models as _evals  # noqa: F401  (eval_runs table for the FK)
from devpilot.runs.domain import RunStatus


class Workspace(UUIDPk, Timestamps, Base):
    """Isolation boundary. Single-user for now, but every owned row carries workspace_id."""

    __tablename__ = "workspaces"
    name: Mapped[str] = mapped_column(String(120))
    # Null for the local-mode workspace. With GitHub sign-in, each user owns one workspace.
    owner_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )


class Run(UUIDPk, Timestamps, Base):
    __tablename__ = "runs"

    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), index=True)
    status: Mapped[RunStatus] = mapped_column(
        Enum(RunStatus, name="run_status", values_callable=lambda e: [m.value for m in e]),
        default=RunStatus.QUEUED,
    )
    agent: Mapped[str] = mapped_column(String(64))
    input: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    # What ran, so results can be compared across agent versions and providers.
    agent_version: Mapped[str | None] = mapped_column(String(64))
    provider: Mapped[str | None] = mapped_column(String(64))
    model: Mapped[str | None] = mapped_column(String(120))
    # The exact pull request content the run saw (excluded files carry no content).
    snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    summary: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    usage_estimated: Mapped[bool | None] = mapped_column(Boolean)
    # Set when the run is one case of an evaluation (Eval Lab); such runs stay out of Runs.
    eval_run_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("eval_runs.id", ondelete="CASCADE"), index=True
    )
    # Monotonic counter for this run's events; bumped in the same transaction as the event insert.
    last_event_seq: Mapped[int] = mapped_column(Integer, default=0)


class RunEvent(Base):
    """Append-only record of what happened in a run. Never updated, never deleted.

    `seq` is per-run and gap-free, which lets an SSE client resume with Last-Event-ID.
    """

    __tablename__ = "run_events"
    __table_args__ = (UniqueConstraint("run_id", "seq"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    seq: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
