"""Write the legacy label map and scopes. The ledger is not touched."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.migration.curate import (
    LabelPlan,
    category_names,
    detail_pairs,
    held_back,
    missing_categories,
    plan_labels,
    scope_labels,
    scope_role,
    subcategory_code,
    unknown_scopes,
)
from moneta.models import (
    Category,
    HouseholdMember,
    LegacyLabelMap,
    Scope,
    ScopeShare,
    Subcategory,
    Tag,
)
from moneta_contracts.legacy import LegacyWorkbook

_EPOCH = date(2000, 1, 1)
_CHILD_CODES = ("child_1", "child_2")


@dataclass(frozen=True)
class Outcome:
    """What a dry run prepared, or why it wrote nothing."""

    scopes: int
    labels: int
    anomalies: int
    held_back: int
    code: str | None
    names: tuple[str, ...]


def dry_run(
    db: DbSession,
    book: LegacyWorkbook,
    members: Mapping[str, str],
    cutoff: date | None,
    children: Sequence[str] = (),
) -> Outcome:
    """Store unapplied mappings and scopes for a workbook.

    An unknown category or scope writes nothing. A second run leaves a mapping
    the person has edited. No ledger row is inserted.

    Returns:
        The counts, or a refusal code and the names that blocked the run.
    """
    _bind_children(db, children)
    missing = missing_categories(_known(db), category_names(book))
    if missing:
        return _refused("unknown_category", missing)
    labels = scope_labels(book)
    unknown = unknown_scopes(labels)
    if unknown:
        return _refused("unknown_scope", unknown)
    scopes = _bind_all(db, labels, members, book.start_date)
    planned = plan_labels(detail_pairs(book))
    for plan in planned:
        _store(db, plan)
    kept = held_back(_dates(book), cutoff)
    return Outcome(scopes, len(planned), len(book.anomalies), kept, None, ())


def _refused(code: str, names: tuple[str, ...]) -> Outcome:
    """Build a refusal that stored nothing.

    Returns:
        The refusal.
    """
    return Outcome(0, 0, 0, 0, code, names)


def _known(db: DbSession) -> set[str]:
    """Return the legacy category names the taxonomy already has.

    Returns:
        The names.
    """
    found: set[str] = set()
    for name in db.scalars(select(Category.legacy_name)):
        if isinstance(name, str):
            found.add(name)
    return found


def _bind_children(db: DbSession, names: Sequence[str]) -> None:
    """Give the seeded child categories the legacy names of this household."""
    fresh = [name for name in names if name not in _known(db)]
    free = db.scalars(
        select(Category)
        .where(Category.code.in_(_CHILD_CODES), Category.legacy_name.is_(None))
        .order_by(Category.code)
    ).all()
    for category, name in zip(free, fresh, strict=False):
        category.legacy_name = name
        category.label = _names(name.removeprefix("Despesas ").strip())
    db.flush()


def _dates(book: LegacyWorkbook) -> tuple[date, ...]:
    """Return the value dates of the bank rows.

    Returns:
        The dates.
    """
    return tuple(row.value_date for row in book.conta)


def _bind_all(
    db: DbSession,
    labels: Sequence[str],
    members: Mapping[str, str],
    start: date | None,
) -> int:
    """Bind each known scope label.

    Returns:
        How many labels were bound.
    """
    adults: list[HouseholdMember] = []
    for label in labels:
        bound = _bind(db, label, members)
        if bound is not None:
            adults.append(bound)
    _shares(db, adults, start)
    return len(labels)


def _bind(db: DbSession, label: str, members: Mapping[str, str]) -> HouseholdMember | None:
    """Bind one scope label.

    Returns:
        The personal member, or None for the joint scope.
    """
    if scope_role(label) == "joint":
        _joint(db)
        return None
    return _personal(db, label, members)


def _joint(db: DbSession) -> None:
    """Point the seeded joint scope at the legacy label."""
    row = db.scalars(select(Scope).where(Scope.code == "joint")).one()
    if row.legacy_label is None:
        row.legacy_label = "Conjunta"


def _personal(db: DbSession, label: str, members: Mapping[str, str]) -> HouseholdMember:
    """Find or create the member for a personal scope.

    Returns:
        The member.
    """
    found = db.scalars(
        select(HouseholdMember)
        .join(Scope, Scope.member_id == HouseholdMember.id)
        .where(Scope.legacy_label == label)
    ).one_or_none()
    if found is not None:
        found.display_name = _display(label, members)
        return found
    return _create_personal(db, label, members)


def _create_personal(db: DbSession, label: str, members: Mapping[str, str]) -> HouseholdMember:
    """Create a member and a personal scope.

    Returns:
        The member.
    """
    member = HouseholdMember(
        display_name=_display(label, members),
        kind="adult",
        is_settlement_party=True,
        active=True,
    )
    db.add(member)
    db.flush()
    db.add(
        Scope(
            code=_scope_code(label),
            label=_names(label),
            kind="personal",
            member_id=member.id,
            legacy_label=label,
        )
    )
    db.flush()
    return member


def _display(label: str, members: Mapping[str, str]) -> str:
    """Return the display name for a personal scope.

    Returns:
        The name given on the command, or the suffix of the legacy label.
    """
    named = members.get(label)
    if named is None:
        return label.removeprefix("Isolada - ").strip()
    return named


def _scope_code(label: str) -> str:
    """Return a stable scope code for a legacy label.

    Returns:
        A code derived from the label.
    """
    return f"p{sha256(label.encode()).hexdigest()[:8]}"


def _shares(db: DbSession, adults: Sequence[HouseholdMember], start: date | None) -> None:
    """Record an even split when the workbook names exactly two adults."""
    valid_from = _EPOCH if start is None else start
    joint_id = _joint_id(db) if len(adults) == 2 else None
    for member in adults:
        if joint_id is not None:
            _share(db, joint_id, member.id, valid_from)


def _joint_id(db: DbSession) -> UUID:
    """Return the seeded joint scope.

    Returns:
        The scope id.
    """
    return db.scalars(select(Scope).where(Scope.code == "joint")).one().id


def _share(db: DbSession, scope_id: UUID, member_id: UUID, valid_from: date) -> None:
    """Record one half share once."""
    if db.get(ScopeShare, (scope_id, member_id, valid_from)) is None:
        db.add(
            ScopeShare(
                scope_id=scope_id,
                member_id=member_id,
                share_bp=5000,
                valid_from=valid_from,
            )
        )


def _store(db: DbSession, plan: LabelPlan) -> None:
    """Store one proposal unless that pair is already mapped."""
    category = db.scalars(select(Category).where(Category.legacy_name == plan.category)).one()
    sub = _subcategory(db, category, plan.subcategory)
    _map(db, plan, sub.id, _tags(db, plan))


def _subcategory(db: DbSession, category: Category, name: str) -> Subcategory:
    """Find or create the subcategory a proposal names.

    Returns:
        The subcategory.
    """
    code = subcategory_code(name)
    found = db.scalars(
        select(Subcategory).where(
            Subcategory.category_id == category.id,
            Subcategory.code == code,
        )
    ).one_or_none()
    if found is not None:
        return found
    row = Subcategory(category_id=category.id, code=code, label=_names(name), active=True)
    db.add(row)
    db.flush()
    return row


def _tags(db: DbSession, plan: LabelPlan) -> list[UUID]:
    """Return the tag ids a proposal adds.

    Returns:
        An empty list when the proposal has no tag.
    """
    if plan.tag is None:
        return []
    return [_tag(db, plan.tag, plan.kind).id]


def _tag(db: DbSession, name: str, kind: str) -> Tag:
    """Find or create a tag.

    Returns:
        The tag.
    """
    found = db.scalars(select(Tag).where(Tag.name == name)).one_or_none()
    if found is not None:
        return found
    row = Tag(name=name, kind=kind)
    db.add(row)
    db.flush()
    return row


def _map(db: DbSession, plan: LabelPlan, subcategory_id: UUID, tags: list[UUID]) -> None:
    """Insert a mapping once. An existing row is left as the person edited it."""
    found = db.scalars(
        select(LegacyLabelMap).where(
            LegacyLabelMap.legacy_category == plan.category,
            LegacyLabelMap.legacy_label == plan.label,
        )
    ).one_or_none()
    if found is not None:
        return
    db.add(
        LegacyLabelMap(
            legacy_category=plan.category,
            legacy_label=plan.label,
            subcategory_id=subcategory_id,
            tag_ids=tags,
            applied=False,
        )
    )


def _names(name: str) -> dict[str, object]:
    """Return bilingual labels. The rare bucket has an English name.

    Returns:
        The label document.
    """
    label: dict[str, object] = {}
    label["pt-PT"] = name
    label["en"] = "Other" if name == "Outros" else name
    return label
