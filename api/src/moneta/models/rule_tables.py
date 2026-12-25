"""Rules, jobs, and reporting inputs. Versioned classification rules."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from moneta.models.base import Base, timestamp_now, uuid_pk


class RuleGroup(Base):
    """A named set of rules the household can enable together."""

    __tablename__ = "rule_group"

    id: Mapped[UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(CITEXT, unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    sort: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class Rule(Base):
    """A versioned condition and action. Archiving clears its priority."""

    __tablename__ = "rule"
    __table_args__ = (
        CheckConstraint(
            "origin in ('manual', 'from_transaction', 'suggestion', 'imported')",
            name="origin",
        ),
        CheckConstraint(
            "(archived_at IS NULL) = (priority IS NOT NULL)",
            name="rule_archived_has_no_priority",
        ),
        UniqueConstraint("priority", deferrable=True, initially="DEFERRED"),
        Index("ix_rule_created_from_txn_id", "created_from_txn_id"),
    )

    id: Mapped[UUID] = uuid_pk()
    group_id: Mapped[UUID | None] = mapped_column(ForeignKey("rule_group.id"))
    name: Mapped[str] = mapped_column(CITEXT, unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[int | None] = mapped_column(Integer)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    match: Mapped[dict[str, object]] = mapped_column(JSONB)
    action: Mapped[dict[str, object]] = mapped_column(JSONB)
    origin: Mapped[str] = mapped_column(Text)
    created_from_txn_id: Mapped[UUID | None] = mapped_column(ForeignKey("txn.id"))
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("app_user.id"))
    updated_by: Mapped[UUID] = mapped_column(ForeignKey("app_user.id"))
    created_at: Mapped[datetime] = timestamp_now()
    updated_at: Mapped[datetime] = timestamp_now()


class RuleRevision(Base):
    """The snapshot of a rule at one version."""

    __tablename__ = "rule_revision"
    __table_args__ = (UniqueConstraint("rule_id", "version"),)

    id: Mapped[UUID] = uuid_pk()
    rule_id: Mapped[UUID] = mapped_column(ForeignKey("rule.id"))
    version: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict[str, object]] = mapped_column(JSONB)
    changed_by: Mapped[UUID] = mapped_column(ForeignKey("app_user.id"))
    changed_at: Mapped[datetime] = timestamp_now()
    change_note: Mapped[str | None] = mapped_column(Text)


class RuleStat(Base):
    """How often a rule was accepted, and how often a person changed it."""

    __tablename__ = "rule_stat"

    rule_id: Mapped[UUID] = mapped_column(ForeignKey("rule.id"), primary_key=True)
    hits_total: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    hits_30d: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    last_hit_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    overridden_total: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    last_overridden_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RuleSuggestion(Base):
    """A proposed rule from confirmed history. Open rows are unique per merchant and sign."""

    __tablename__ = "rule_suggestion"
    __table_args__ = (
        CheckConstraint("status in ('open', 'accepted', 'dismissed')", name="status"),
        CheckConstraint("sign in ('debit', 'credit')", name="sign"),
        Index(
            "uq_rule_suggestion_open",
            "merchant_key",
            "sign",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
    )

    id: Mapped[UUID] = uuid_pk()
    merchant_key: Mapped[str] = mapped_column(Text)
    sign: Mapped[str] = mapped_column(Text)
    proposed: Mapped[dict[str, object]] = mapped_column(JSONB)
    support: Mapped[int] = mapped_column(Integer)
    share_bp: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'open'"))
    snooze_until: Mapped[date | None] = mapped_column(Date)
    rule_id: Mapped[UUID | None] = mapped_column(ForeignKey("rule.id"))
    created_at: Mapped[datetime] = timestamp_now()


class RuleLint(Base):
    """One empirical finding about a rule at a ruleset version."""

    __tablename__ = "rule_lint"
    __table_args__ = (Index("ix_rule_lint_rule_id", "rule_id"),)

    id: Mapped[UUID] = uuid_pk()
    rule_id: Mapped[UUID] = mapped_column(ForeignKey("rule.id"))
    code: Mapped[str] = mapped_column(Text)
    detail: Mapped[dict[str, object]] = mapped_column(JSONB)
    computed_at: Mapped[datetime] = timestamp_now()
    ruleset_version: Mapped[int] = mapped_column(Integer)
