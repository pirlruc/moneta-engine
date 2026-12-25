"""A confirmed source line and the links between lines."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import CHAR
from sqlalchemy.orm import Mapped, mapped_column

from moneta.models.base import Base, timestamp_now, uuid_pk

_TXN_TYPES = (
    "'refund', 'purchase', 'direct_debit', 'withdrawal', 'fx_fee', 'fee', 'tax', "
    "'social_security', 'bill_payment', 'investment', 'transfer_out', 'transfer_in', 'other'"
)
_SOURCES = "'rule', 'history', 'model', 'manual', 'legacy', 'inherited', 'template'"


class Txn(Base):
    """One source line, registered only after a person confirms it."""

    __tablename__ = "txn"
    __table_args__ = (
        CheckConstraint(f"txn_type in ({_TXN_TYPES})", name="txn_type"),
        UniqueConstraint("account_id", "fingerprint", "occurrence"),
        Index("ix_txn_account_id_value_date", "account_id", "value_date"),
        Index("ix_txn_value_date_id", text("value_date DESC"), text("id DESC")),
        Index(
            "ix_txn_merchant_key_value_date_id",
            "merchant_key",
            text("value_date DESC"),
            text("id DESC"),
        ),
        Index("ix_txn_batch_id", "batch_id"),
        Index("ix_txn_statement_id", "statement_id"),
        Index(
            "ix_txn_description_norm_trgm",
            "description_norm",
            postgresql_using="gin",
            postgresql_ops={"description_norm": "gin_trgm_ops"},
        ),
    )

    id: Mapped[UUID] = uuid_pk()
    account_id: Mapped[UUID] = mapped_column(ForeignKey("account.id"))
    batch_id: Mapped[UUID | None] = mapped_column(ForeignKey("import_batch.id"))
    statement_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("statement.id", use_alter=True, name="fk_txn_statement_id_statement")
    )
    booking_date: Mapped[date] = mapped_column(Date)
    value_date: Mapped[date] = mapped_column(Date)
    description_raw: Mapped[str] = mapped_column(Text)
    description_norm: Mapped[str] = mapped_column(Text)
    merchant_key: Mapped[str] = mapped_column(Text)
    txn_type: Mapped[str] = mapped_column(Text)
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(CHAR(3))
    original_amount_minor: Mapped[int | None] = mapped_column(BigInteger)
    original_currency: Mapped[str | None] = mapped_column(CHAR(3))
    fx_rate: Mapped[Decimal | None] = mapped_column(Numeric(14, 6))
    balance_after_minor: Mapped[int | None] = mapped_column(BigInteger)
    fingerprint: Mapped[bytes] = mapped_column(LargeBinary)
    occurrence: Mapped[int] = mapped_column(SmallInteger)
    confirmed_by: Mapped[UUID] = mapped_column(ForeignKey("app_user.id"))
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    legacy: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = timestamp_now()
    updated_at: Mapped[datetime] = timestamp_now()


class TxnLink(Base):
    """A fee, refund, settlement, or withdrawal tied to another registered line."""

    __tablename__ = "txn_link"
    __table_args__ = (
        CheckConstraint(
            "link_type in ('fx_fee', 'refund', 'card_settlement', 'cash_withdrawal')",
            name="link_type",
        ),
        CheckConstraint("created_by in ('auto', 'manual')", name="created_by"),
        UniqueConstraint("from_txn_id", "link_type"),
        Index("ix_txn_link_to_txn_id", "to_txn_id"),
    )

    id: Mapped[UUID] = uuid_pk()
    from_txn_id: Mapped[UUID] = mapped_column(ForeignKey("txn.id"))
    to_txn_id: Mapped[UUID] = mapped_column(ForeignKey("txn.id"))
    link_type: Mapped[str] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Text)
