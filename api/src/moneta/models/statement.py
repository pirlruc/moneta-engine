"""One card-statement period."""

from datetime import date
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    ForeignKey,
    Index,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from moneta.models.base import Base, uuid_pk

_TXN_TYPES = (
    "'refund', 'purchase', 'direct_debit', 'withdrawal', 'fx_fee', 'fee', 'tax', "
    "'social_security', 'bill_payment', 'investment', 'transfer_out', 'transfer_in', 'other'"
)
_SOURCES = "'rule', 'history', 'model', 'manual', 'legacy', 'inherited', 'template'"


class Statement(Base):
    """One card-statement period. Settlement points at the bank debit once confirmed."""

    __tablename__ = "statement"
    __table_args__ = (
        Index("ix_statement_account_id", "account_id"),
        Index("ix_statement_batch_id", "batch_id"),
        Index("ix_statement_settlement_txn_id", "settlement_txn_id"),
    )

    id: Mapped[UUID] = uuid_pk()
    account_id: Mapped[UUID] = mapped_column(ForeignKey("account.id"))
    batch_id: Mapped[UUID | None] = mapped_column(ForeignKey("import_batch.id"))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    statement_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    previous_balance_minor: Mapped[int] = mapped_column(BigInteger)
    purchases_minor: Mapped[int] = mapped_column(BigInteger)
    payments_minor: Mapped[int] = mapped_column(BigInteger)
    new_balance_minor: Mapped[int] = mapped_column(BigInteger)
    amount_debited_minor: Mapped[int] = mapped_column(BigInteger)
    cashback_reported_minor: Mapped[int | None] = mapped_column(BigInteger)
    settlement_txn_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("txn.id", use_alter=True, name="fk_statement_settlement_txn_id_txn")
    )
    reconciled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
