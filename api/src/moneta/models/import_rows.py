"""Staged lines that are not part of the ledger."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from moneta.models.base import Base, uuid_pk

_TXN_TYPES = (
    "'refund', 'purchase', 'direct_debit', 'withdrawal', 'fx_fee', 'fee', 'tax', "
    "'social_security', 'bill_payment', 'investment', 'transfer_out', 'transfer_in', 'other'"
)
_SOURCES = "'rule', 'history', 'model', 'manual', 'legacy', 'inherited', 'template'"


class ImportRow(Base):
    """A staged line.

    Totals omit it. The pending figure counts rows still awaiting confirmation.
    """

    __tablename__ = "import_row"
    __table_args__ = (
        CheckConstraint("confidence_band in ('high', 'medium', 'low')", name="confidence_band"),
        CheckConstraint("status in ('pending', 'confirmed', 'skipped')", name="status"),
        CheckConstraint(
            "skip_reason is null or skip_reason in ('duplicate', 'not_ours', 'other')",
            name="skip_reason",
        ),
        Index("ix_import_row_status_batch_id", "status", "batch_id"),
        Index(
            "ix_import_row_fingerprint_pending",
            "fingerprint",
            postgresql_where=text("status = 'pending'"),
        ),
        Index(
            "ix_import_row_pending_value_date_id",
            text("value_date DESC"),
            text("id DESC"),
            postgresql_where=text("status = 'pending'"),
        ),
        Index("ix_import_row_group_id", "group_id", postgresql_where=text("group_id IS NOT NULL")),
        Index("ix_import_row_batch_id_row_no", "batch_id", "row_no"),
        Index("ix_import_row_txn_id", "txn_id"),
        Index("ix_import_row_duplicate_of_txn_id", "duplicate_of_txn_id"),
        Index("ix_import_row_duplicate_of_row_id", "duplicate_of_row_id"),
    )

    id: Mapped[UUID] = uuid_pk()
    batch_id: Mapped[UUID] = mapped_column(ForeignKey("import_batch.id", ondelete="CASCADE"))
    row_no: Mapped[int] = mapped_column(Integer)
    parsed: Mapped[dict[str, object]] = mapped_column(JSONB)
    fingerprint: Mapped[bytes] = mapped_column(LargeBinary)
    occurrence: Mapped[int] = mapped_column(Integer)
    duplicate_of_txn_id: Mapped[UUID | None] = mapped_column(ForeignKey("txn.id"))
    duplicate_of_row_id: Mapped[UUID | None] = mapped_column(ForeignKey("import_row.id"))
    group_id: Mapped[UUID | None]
    proposal: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    proposal_hash: Mapped[bytes | None] = mapped_column(LargeBinary)
    proposal_ruleset_version: Mapped[int | None] = mapped_column(Integer)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    confidence_band: Mapped[str | None] = mapped_column(Text)
    edited: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'pending'"))
    skip_reason: Mapped[str | None] = mapped_column(Text)
    txn_id: Mapped[UUID | None] = mapped_column(ForeignKey("txn.id"))
    decided_by: Mapped[UUID | None] = mapped_column(ForeignKey("app_user.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    explanation: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    # A copy of `parsed['value_date']` for the inbox order: the cast is not immutable, and
    # `alembic check` cannot compare an index on the expression.
    value_date: Mapped[date | None] = mapped_column(Date)
