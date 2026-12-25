"""Rules, jobs, and reporting inputs. Reclassify runs, templates, and jobs."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from moneta.models.base import Base, timestamp_now, uuid_pk


class ReclassifyRun(Base):
    """A preview of relabelling registered lines, then an optional apply."""

    __tablename__ = "reclassify_run"
    __table_args__ = (
        CheckConstraint("kind in ('rule', 'ruleset')", name="kind"),
        CheckConstraint(
            "status in ('previewed', 'applying', 'applied', 'reverted', 'stale', 'failed')",
            name="status",
        ),
    )

    id: Mapped[UUID] = uuid_pk()
    kind: Mapped[str] = mapped_column(Text)
    rule_id: Mapped[UUID | None] = mapped_column(ForeignKey("rule.id"))
    rule_version: Mapped[int | None] = mapped_column(Integer)
    ruleset_version: Mapped[int] = mapped_column(Integer)
    filter: Mapped[dict[str, object]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text)
    counts: Mapped[dict[str, object]] = mapped_column(JSONB)
    result_hash: Mapped[bytes] = mapped_column(LargeBinary)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = timestamp_now()
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reverted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReclassifyItem(Base):
    """The before and after of one line in a reclassify run."""

    __tablename__ = "reclassify_item"
    __table_args__ = (Index("ix_reclassify_item_txn_id", "txn_id"),)

    run_id: Mapped[UUID] = mapped_column(
        ForeignKey("reclassify_run.id", ondelete="CASCADE"), primary_key=True
    )
    txn_id: Mapped[UUID] = mapped_column(ForeignKey("txn.id"), primary_key=True)
    before: Mapped[dict[str, object]] = mapped_column(JSONB)
    after: Mapped[dict[str, object]] = mapped_column(JSONB)
    applied: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class SplitTemplate(Base):
    """A reusable split. Parts are validated by the contract before they are stored."""

    __tablename__ = "split_template"

    id: Mapped[UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(Text, unique=True)
    parts: Mapped[list[object]] = mapped_column(JSONB)


class ModelRun(Base):
    """One trained classifier. At most one row is active."""

    __tablename__ = "model_run"
    __table_args__ = (
        Index("uq_model_run_active", "active", unique=True, postgresql_where=text("active")),
    )

    id: Mapped[UUID] = uuid_pk()
    version: Mapped[str] = mapped_column(Text, unique=True)
    trained_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    n_samples: Mapped[int] = mapped_column(Integer)
    metrics: Mapped[dict[str, str]] = mapped_column(JSONB)
    thresholds: Mapped[dict[str, str]] = mapped_column(JSONB)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class Job(Base):
    """A background unit of work. Payloads carry ids, not file bytes."""

    __tablename__ = "job"
    __table_args__ = (
        CheckConstraint(
            "status in ('queued', 'running', 'done', 'failed', 'dead')",
            name="status",
        ),
        Index("ix_job_status_run_after", "status", "run_after"),
        Index(
            "uq_job_dedupe_key_queued",
            "dedupe_key",
            unique=True,
            postgresql_where=text("status = 'queued'"),
        ),
    )

    id: Mapped[UUID] = uuid_pk()
    kind: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, object]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'queued'"))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("3"))
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = timestamp_now()
    dedupe_key: Mapped[str | None] = mapped_column(Text)
    claim_token: Mapped[UUID | None]
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
