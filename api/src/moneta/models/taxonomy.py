"""Household, scopes, and categories. Revision 0002."""

from datetime import date
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, CITEXT, JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from moneta.models.base import Base, uuid_pk

_LABEL = (
    "jsonb_typeof({name} -> 'pt-PT') = 'string' "
    "AND length(btrim({name} ->> 'pt-PT')) > 0 "
    "AND ({name} -> 'en' IS NULL OR ("
    "jsonb_typeof({name} -> 'en') = 'string' AND length(btrim({name} ->> 'en')) > 0))"
)


def _label_check(name: str = "label") -> CheckConstraint:
    """Require a non-empty pt-PT label and a non-blank English label when present.

    Returns:
        The check constraint for that JSON column.
    """
    return CheckConstraint(_LABEL.format(name=name), name=f"{name}_pt")


class HouseholdMember(Base):
    """A person, child, or pet the ledger can name. Not a login."""

    __tablename__ = "household_member"
    __table_args__ = (CheckConstraint("kind in ('adult', 'child', 'pet', 'other')", name="kind"),)

    id: Mapped[UUID] = uuid_pk()
    display_name: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    is_settlement_party: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class Scope(Base):
    """Who carries a cost: the household jointly, or one member."""

    __tablename__ = "scope"
    __table_args__ = (
        _label_check(),
        CheckConstraint("kind in ('joint', 'personal')", name="kind"),
        CheckConstraint(
            "(kind = 'personal' AND member_id IS NOT NULL) "
            "OR (kind = 'joint' AND member_id IS NULL)",
            name="member_matches_kind",
        ),
    )

    id: Mapped[UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(Text, unique=True)
    label: Mapped[dict[str, object]] = mapped_column(JSONB)
    kind: Mapped[str] = mapped_column(Text)
    member_id: Mapped[UUID | None] = mapped_column(ForeignKey("household_member.id"))
    legacy_label: Mapped[str | None] = mapped_column(Text, unique=True)


class ScopeShare(Base):
    """A member's share of a joint scope, in basis points, from a date."""

    __tablename__ = "scope_share"
    __table_args__ = (CheckConstraint("share_bp between 0 and 10000", name="share_bp"),)

    scope_id: Mapped[UUID] = mapped_column(ForeignKey("scope.id"), primary_key=True)
    member_id: Mapped[UUID] = mapped_column(ForeignKey("household_member.id"), primary_key=True)
    share_bp: Mapped[int] = mapped_column(Integer)
    valid_from: Mapped[date] = mapped_column(Date, primary_key=True)


class Category(Base):
    """A curated total. Only expenses have a budget class."""

    __tablename__ = "category"
    __table_args__ = (
        _label_check(),
        CheckConstraint(
            "kind in ('expense', 'income', 'transfer', 'investment', 'settlement', 'withdrawal')",
            name="kind",
        ),
        CheckConstraint(
            "(kind = 'expense' AND budget_class in ('fixed', 'discretionary')) "
            "OR (kind <> 'expense' AND budget_class = 'none')",
            name="budget_matches_kind",
        ),
    )

    id: Mapped[UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(Text, unique=True)
    label: Mapped[dict[str, object]] = mapped_column(JSONB)
    kind: Mapped[str] = mapped_column(Text)
    budget_class: Mapped[str] = mapped_column(Text)
    sort: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    legacy_name: Mapped[str | None] = mapped_column(Text, unique=True)


class Subcategory(Base):
    """A curated detail under one category."""

    __tablename__ = "subcategory"
    __table_args__ = (_label_check(), UniqueConstraint("category_id", "code"))

    id: Mapped[UUID] = uuid_pk()
    category_id: Mapped[UUID] = mapped_column(ForeignKey("category.id"))
    code: Mapped[str] = mapped_column(Text)
    label: Mapped[dict[str, object]] = mapped_column(JSONB)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")


class Tag(Base):
    """A free label: a trip, an event, a project, or a person."""

    __tablename__ = "tag"
    __table_args__ = (
        CheckConstraint("kind in ('trip', 'event', 'project', 'person', 'other')", name="kind"),
    )

    id: Mapped[UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(CITEXT, unique=True)
    kind: Mapped[str] = mapped_column(Text)


class LegacyLabelMap(Base):
    """How a legacy detail label becomes a subcategory and tags."""

    __tablename__ = "legacy_label_map"
    __table_args__ = (UniqueConstraint("legacy_category", "legacy_label"),)

    id: Mapped[UUID] = uuid_pk()
    legacy_category: Mapped[str] = mapped_column(Text)
    legacy_label: Mapped[str] = mapped_column(Text)
    subcategory_id: Mapped[UUID | None] = mapped_column(ForeignKey("subcategory.id"))
    tag_ids: Mapped[list[UUID]] = mapped_column(
        ARRAY(PG_UUID(as_uuid=True)),
        nullable=False,
        server_default=text("'{}'::uuid[]"),
    )
    applied: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")


class MerchantAlias(Base):
    """A pattern that rewrites a merchant before rules and the model see it."""

    __tablename__ = "merchant_alias"

    id: Mapped[UUID] = uuid_pk()
    pattern: Mapped[str] = mapped_column(Text)
    is_regex: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    canonical: Mapped[str] = mapped_column(Text)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
