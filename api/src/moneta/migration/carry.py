"""Turn staged overlap rows into the allocations a new line should confirm."""

from collections.abc import Sequence
from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.migration.apply import matching_rows
from moneta.migration.curate import scope_role
from moneta.models import Category, LegacyLabelMap, LegacyOverlap, Scope, Subcategory, Tag


def carried_many(
    db: DbSession,
    wanted: Sequence[tuple[date, str, int]],
) -> list[list[dict[str, object]] | None]:
    """Ask for the carried labels of many lines at once.

    One query finds the days and descriptions that have staged rows, and only those lines
    are looked at again.

    Args:
        db: The session.
        wanted: The value date, description, and amount of each line.

    Returns:
        What `carried_parts` says for each line.
    """
    stmt = select(LegacyOverlap.value_date, LegacyOverlap.description_norm).where(
        LegacyOverlap.value_date.in_({day for day, _, _ in wanted}),
        LegacyOverlap.claimed_txn_id.is_(None),
    )
    staged = set(db.execute(stmt).all())
    return [
        carried_parts(db, day, norm, amount) if (day, norm) in staged else None
        for day, norm, amount in wanted
    ]


def carried_parts(
    db: DbSession,
    value_date: date,
    norm: str,
    amount_minor: int,
) -> list[dict[str, object]] | None:
    """Return legacy allocations when staged rows sum to the line.

    Returns:
        The parts, or None when nothing matches or a label cannot be resolved.
    """
    rows = matching_rows(db, value_date, norm, amount_minor)
    if rows is None:
        return None
    ready: list[dict[str, object]] = []
    for row in rows:
        part = _part(db, row)
        if part is None:
            return None
        ready.append(part)
    return ready


def _part(db: DbSession, row: LegacyOverlap) -> dict[str, object] | None:
    """Build one allocation. An unknown scope or category carries nothing.

    Returns:
        The allocation, or None when the row cannot be labelled.
    """
    scope = _scope_code(db, row.scope_label)
    category = _category_code(db, row.legacy_category)
    if scope is None or category is None:
        return None
    sub, tags = _detail(db, row)
    return {
        "amount_minor": row.amount_minor,
        "note": None,
        "source": "legacy",
        "tags": tags,
        "scope_code": scope,
        "category_code": category,
        "subcategory_code": sub,
        "beneficiary_id": None,
    }


def _scope_code(db: DbSession, label: str) -> str | None:
    """Return the scope code a workbook label names.

    Returns:
        The code, or None when the label is not a known scope.
    """
    role = scope_role(label)
    if role == "joint":
        return "joint"
    if role != "personal":
        return None
    return db.scalars(select(Scope.code).where(Scope.legacy_label == label)).first()


def _category_code(db: DbSession, name: str) -> str | None:
    """Return the category code for a legacy category name.

    Returns:
        The code, or None when the name is unknown.
    """
    return db.scalars(select(Category.code).where(Category.legacy_name == name)).first()


def _detail(db: DbSession, row: LegacyOverlap) -> tuple[str | None, list[str]]:
    """Return the mapped subcategory code and tag names.

    Returns:
        No subcategory when the row has no detail or the map was cleared.
    """
    if row.legacy_label is None:
        return None, []
    mapped = _map(db, row.legacy_category, row.legacy_label)
    if mapped is None or mapped.subcategory_id is None:
        return None, []
    code = db.scalars(select(Subcategory.code).where(Subcategory.id == mapped.subcategory_id)).one()
    return code, _names(db, list(mapped.tag_ids))


def _map(db: DbSession, category: str, label: str) -> LegacyLabelMap | None:
    """Return the stored map for one detail.

    Returns:
        The map, or None when this detail was not curated.
    """
    stmt = select(LegacyLabelMap).where(
        LegacyLabelMap.legacy_category == category,
        LegacyLabelMap.legacy_label == label,
    )
    return db.scalars(stmt).first()


def _names(db: DbSession, tag_ids: list[UUID]) -> list[str]:
    """Return the tag names that still exist.

    Returns:
        The names, skipping an id that was removed.
    """
    names: list[str] = []
    for tag_id in tag_ids:
        name = db.scalars(select(Tag.name).where(Tag.id == tag_id)).first()
        if isinstance(name, str):
            names.append(name)
    return names
