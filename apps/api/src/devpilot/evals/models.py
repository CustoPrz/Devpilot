"""An evaluation run: one review run per case of a suite, with the answer key frozen at start."""

from typing import Any
from uuid import UUID

from sqlalchemy import ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from devpilot.db import Base, Timestamps, UUIDPk


class EvalRun(UUIDPk, Timestamps, Base):
    __tablename__ = "eval_runs"

    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), index=True)
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    suite: Mapped[str] = mapped_column(String(80))
    provider: Mapped[str] = mapped_column(String(64))  # provider id chosen, e.g. "ollama"
    model: Mapped[str | None] = mapped_column(String(120))
    agent_version: Mapped[str] = mapped_column(String(64))
    # The cases exactly as they were when the evaluation started. Scores are computed from
    # this copy, so editing a case file later never rewrites an old result.
    cases: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
