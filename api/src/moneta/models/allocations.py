"""Accounts, staging, and the confirmed ledger. Parts of a confirmed line."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from moneta.models.base import Base, uuid_pk

_TXN_TYPES = (
    "'refund', 'purchase', 'direct_debit', 'withdrawal', 'fx_fee', 'fee', 'tax', "
    "'social_security', 'bill_payment', 'investment', 'transfer_out', 'transfer_in', 'other'"
)
_SOURCES = "'rule', 'history', 'model', 'manual', 'legacy', 'inherited', 'template'"


class Allocation(Base):
    """One labelled part of a confirmed line. The parts sum to the line."""

    __tablename__ = "allocation"
    __table_args__ = (
        CheckConstraint(f"source in ({_SOURCES})", name="source"),
        UniqueConstraint("txn_id", "position"),
        Index("ix_allocation_category_id", "category_id"),
        Index("ix_allocation_scope_id", "scope_id"),
        Index("ix_allocation_rule_id", "rule_id"),
    )

    id: Mapped[UUID] = uuid_pk()
    txn_id: Mapped[UUID] = mapped_column(ForeignKey("txn.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(SmallInteger)
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    scope_id: Mapped[UUID] = mapped_column(ForeignKey("scope.id"))
    category_id: Mapped[UUID] = mapped_column(ForeignKey("category.id"))
    subcategory_id: Mapped[UUID | None] = mapped_column(ForeignKey("subcategory.id"))
    beneficiary_id: Mapped[UUID | None] = mapped_column(ForeignKey("household_member.id"))
    note: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    rule_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("rule.id", use_alter=True, name="fk_allocation_rule_id_rule")
    )
    rule_version: Mapped[int | None] = mapped_column(Integer)
    model_version: Mapped[str | None] = mapped_column(Text)


class AllocationTag(Base):
    """A tag on one part of a line."""

    __tablename__ = "allocation_tag"
    __table_args__ = (Index("ix_allocation_tag_tag_id", "tag_id"),)

    allocation_id: Mapped[UUID] = mapped_column(
        ForeignKey("allocation.id", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[UUID] = mapped_column(ForeignKey("tag.id"), primary_key=True)
