"""Rows held back at cut-over until a new export claims them."""

from datetime import date
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, Date, ForeignKey, Index, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from moneta.models.base import Base, uuid_pk


class LegacyOverlap(Base):
    """One workbook row dated after the cut-over. It is not a ledger line."""

    __tablename__ = "legacy_overlap"
    __table_args__ = (
        CheckConstraint("source in ('conta', 'levantamento', 'cartao')", name="source"),
        Index(
            "ix_legacy_overlap_value_date_description_norm",
            "value_date",
            "description_norm",
        ),
    )

    id: Mapped[UUID] = uuid_pk()
    value_date: Mapped[date] = mapped_column(Date)
    description_norm: Mapped[str] = mapped_column(Text)
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    legacy_category: Mapped[str] = mapped_column(Text)
    legacy_label: Mapped[str | None] = mapped_column(Text)
    scope_label: Mapped[str] = mapped_column(Text)
    row_no: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(Text)
    # No index: the table holds only the rows after the cut-over.
    claimed_txn_id: Mapped[UUID | None] = mapped_column(ForeignKey("txn.id", ondelete="SET NULL"))
