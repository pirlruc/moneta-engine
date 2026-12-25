"""Rules, jobs, and reporting inputs. Cashback, settlement inputs, and settings."""

from datetime import date
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from moneta.models.base import Base, uuid_pk


class CashbackProgram(Base):
    """A cashback programme. Wave 1 computes only the live card programme."""

    __tablename__ = "cashback_program"

    id: Mapped[UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    default_rate_bp: Mapped[int | None] = mapped_column(Integer)
    account_id: Mapped[UUID | None] = mapped_column(ForeignKey("account.id"))


class CashbackEntry(Base):
    """An estimated, statement-reported, or legacy cashback amount."""

    __tablename__ = "cashback_entry"
    __table_args__ = (
        CheckConstraint("source in ('estimated', 'statement', 'legacy')", name="source"),
        Index("ix_cashback_entry_txn_id", "txn_id"),
        Index("ix_cashback_entry_statement_id", "statement_id"),
        Index("ix_cashback_entry_program_id_entry_date", "program_id", "entry_date"),
    )

    id: Mapped[UUID] = uuid_pk()
    program_id: Mapped[UUID] = mapped_column(ForeignKey("cashback_program.id"))
    txn_id: Mapped[UUID | None] = mapped_column(ForeignKey("txn.id"))
    statement_id: Mapped[UUID | None] = mapped_column(ForeignKey("statement.id"))
    entry_date: Mapped[date] = mapped_column(Date)
    merchant: Mapped[str] = mapped_column(Text)
    base_minor: Mapped[int] = mapped_column(BigInteger)
    cashback_minor: Mapped[int] = mapped_column(BigInteger)
    rate_bp: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(Text)


class SettlementAdjustment(Base):
    """A manual correction to the joint settlement, outside the bank lines."""

    __tablename__ = "settlement_adjustment"

    id: Mapped[UUID] = uuid_pk()
    entry_date: Mapped[date] = mapped_column(Date)
    label: Mapped[str] = mapped_column(Text)
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    payer_member_id: Mapped[UUID] = mapped_column(ForeignKey("household_member.id"))
    payee_member_id: Mapped[UUID] = mapped_column(ForeignKey("household_member.id"))


class ReferenceIncome(Base):
    """A monthly income figure used by the reference-rate report."""

    __tablename__ = "reference_income"

    id: Mapped[UUID] = uuid_pk()
    label: Mapped[str] = mapped_column(Text)
    monthly_minor: Mapped[int] = mapped_column(BigInteger)
    months_per_year: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, server_default=text("14")
    )
    valid_from: Mapped[date] = mapped_column(Date)


class Setting(Base):
    """One JSON value. `ruleset_version` is the integer the rule editor locks."""

    __tablename__ = "setting"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[object] = mapped_column(JSONB)
