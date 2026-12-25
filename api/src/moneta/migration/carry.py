"""Turn staged overlap rows into the allocations a new line should confirm."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.migration.apply import summing_rows
from moneta.migration.curate import scope_role
from moneta.models import Category, LegacyLabelMap, LegacyOverlap, Scope, Subcategory, Tag


@dataclass(frozen=True)
class _Names:
    """The codes a workbook label can name."""

    scopes: dict[str, str]
    categories: dict[str, str]
    details: dict[tuple[str, str], tuple[str, list[str]]]


def carried_many(
    db: DbSession,
    wanted: Sequence[tuple[date, str, int]],
) -> list[list[dict[str, object]] | None]:
    """Return, for each line, legacy allocations when staged rows sum to it.

    Args:
        db: The session.
        wanted: The value date, description, and amount of each line.

    Returns:
        The parts of each line, or None when nothing matches or a label cannot be resolved.
    """
    stmt = (
        select(LegacyOverlap)
        .where(
            LegacyOverlap.value_date.in_({day for day, _, _ in wanted}),
            LegacyOverlap.claimed_txn_id.is_(None),
        )
        .order_by(LegacyOverlap.row_no, LegacyOverlap.amount_minor)
    )
    staged: dict[tuple[date, str], list[LegacyOverlap]] = {}
    for row in db.scalars(stmt):
        staged.setdefault((row.value_date, row.description_norm), []).append(row)
    if not staged:
        return [None] * len(wanted)
    names = _names(db)
    return [
        _carried(names, tuple(staged.get((day, norm), ())), amount) for day, norm, amount in wanted
    ]


def _carried(
    names: _Names,
    rows: tuple[LegacyOverlap, ...],
    amount_minor: int,
) -> list[dict[str, object]] | None:
    """Label one line from the rows of its day and description.

    Returns:
        The parts, or None.
    """
    chosen = summing_rows(rows, amount_minor) if rows else None
    if chosen is None:
        return None
    ready: list[dict[str, object]] = []
    for row in chosen:
        part = _part(names, row)
        if part is None:
            return None
        ready.append(part)
    return ready


def _part(names: _Names, row: LegacyOverlap) -> dict[str, object] | None:
    """Build one allocation. An unknown scope or category carries nothing.

    Returns:
        The allocation, or None when the row cannot be labelled.
    """
    scope = _scope_code(names, row.scope_label)
    category = names.categories.get(row.legacy_category)
    if scope is None or category is None:
        return None
    sub, tags = names.details.get((row.legacy_category, row.legacy_label or ""), (None, []))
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


def _scope_code(names: _Names, label: str) -> str | None:
    """Return the scope code a workbook label names.

    Returns:
        The code, or None when the label is not a known scope.
    """
    role = scope_role(label)
    if role == "joint":
        return "joint"
    return names.scopes.get(label) if role == "personal" else None


def _names(db: DbSession) -> _Names:
    """Read the workbook names of scopes, categories, and details.

    Returns:
        The lookups.
    """
    scopes = db.execute(
        select(Scope.legacy_label, Scope.code).where(Scope.legacy_label.is_not(None))
    )
    categories = db.execute(
        select(Category.legacy_name, Category.code).where(Category.legacy_name.is_not(None))
    )
    return _Names(
        {str(label): code for label, code in scopes},
        {str(name): code for name, code in categories},
        _details(db),
    )


def _details(db: DbSession) -> dict[tuple[str, str], tuple[str, list[str]]]:
    """Read the curated details.

    Returns:
        The subcategory code and tag names of each mapped detail.
    """
    tags: dict[UUID, str] = dict(db.execute(select(Tag.id, Tag.name)).tuples().all())
    stmt = select(LegacyLabelMap, Subcategory.code).join(
        Subcategory, Subcategory.id == LegacyLabelMap.subcategory_id
    )
    return {
        (row.legacy_category, row.legacy_label): (
            code,
            [tags[tag_id] for tag_id in row.tag_ids if tag_id in tags],
        )
        for row, code in db.execute(stmt)
    }
