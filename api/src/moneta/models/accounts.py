"""Accounts and the saved mappings used to import them."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import CHAR, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from moneta.models.base import Base, timestamp_now, uuid_pk

_TXN_TYPES = (
    "'refund', 'purchase', 'direct_debit', 'withdrawal', 'fx_fee', 'fee', 'tax', "
    "'social_security', 'bill_payment', 'investment', 'transfer_out', 'transfer_in', 'other'"
)
_SOURCES = "'rule', 'history', 'model', 'manual', 'legacy', 'inherited', 'template'"


class Account(Base):
    """An institution account. The raw identifier is stored only as an HMAC."""

    __tablename__ = "account"
    __table_args__ = (
        CheckConstraint(
            "kind in ('checking', 'credit_card', 'cash', 'investment', 'external')",
            name="kind",
        ),
    )

    id: Mapped[UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    institution: Mapped[str] = mapped_column(Text)
    currency: Mapped[str] = mapped_column(CHAR(3))
    identifier_hmac: Mapped[bytes | None] = mapped_column(LargeBinary)
    identifier_last4: Mapped[str | None] = mapped_column(Text)
    opened_on: Mapped[date | None] = mapped_column(Date)
    closed_on: Mapped[date | None] = mapped_column(Date)
    default_scope_id: Mapped[UUID | None] = mapped_column(ForeignKey("scope.id"))
    settlement_merchant_key: Mapped[str | None] = mapped_column(Text)


class ImportProfile(Base):
    """A saved parser and column mapping."""

    __tablename__ = "import_profile"

    id: Mapped[UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    parser: Mapped[str] = mapped_column(Text)
    options: Mapped[dict[str, object]] = mapped_column(JSONB)
    account_id: Mapped[UUID | None] = mapped_column(ForeignKey("account.id"))


class ImportBatch(Base):
    """One uploaded file. Rows stay in the inbox until a person confirms them."""

    __tablename__ = "import_batch"
    __table_args__ = (
        CheckConstraint("status in ('open', 'done', 'reverted', 'failed')", name="status"),
        # One live batch for each file of an account. A reverted one frees the file.
        Index(
            "uq_import_batch_account_id_file_sha256_live",
            "account_id",
            "file_sha256",
            unique=True,
            postgresql_where=text("status <> 'reverted'"),
        ),
        Index("ix_import_batch_created_at_id", text("created_at DESC"), text("id DESC")),
    )

    id: Mapped[UUID] = uuid_pk()
    account_id: Mapped[UUID] = mapped_column(ForeignKey("account.id"))
    profile_id: Mapped[UUID | None] = mapped_column(ForeignKey("import_profile.id"))
    file_sha256: Mapped[bytes] = mapped_column(LargeBinary)
    file_name: Mapped[str] = mapped_column(Text)
    file_size: Mapped[int] = mapped_column(Integer)
    detected_type: Mapped[str] = mapped_column(Text)
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'open'"))
    stats: Mapped[dict[str, object]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    error_code: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = timestamp_now()
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reverted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
