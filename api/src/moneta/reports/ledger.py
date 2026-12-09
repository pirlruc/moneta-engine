"""Read confirmed allocations for a period. Pending rows are counted apart."""

from collections.abc import Sequence
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.models import Allocation, Category, ImportRow, Scope, ScopeShare, Txn
from moneta.reports.columns import Slice, month_of
from moneta.reports.kinds import classify

_WIDTH = 8


def slices_between(db: DbSession, start: date, end: date) -> tuple[Slice, ...]:
    """Return confirmed parts whose value date falls in the period.

    Returns:
        One slice per allocation. Pending rows are not included.
    """
    stmt = (
        select(
            Txn.value_date,
            Allocation.amount_minor,
            Scope.kind,
            Scope.code,
            Category.code,
            Category.kind,
            Category.budget_class,
            Category.legacy_name,
        )
        .join(Allocation, Allocation.txn_id == Txn.id)
        .join(Scope, Scope.id == Allocation.scope_id)
        .join(Category, Category.id == Allocation.category_id)
        .where(Txn.value_date >= start, Txn.value_date <= end)
    )
    found = [_slice(tuple(row)) for row in db.execute(stmt)]
    return tuple(item for item in found if item is not None)


def pending_between(db: DbSession, start: date, end: date) -> tuple[int, int]:
    """Count staged rows in the period. They are not part of the totals.

    Returns:
        The count and the signed total of those rows.
    """
    stmt = select(ImportRow.parsed).where(ImportRow.status == "pending")
    count = 0
    total = 0
    for (parsed,) in db.execute(stmt):
        amount = _pending_amount(parsed, start, end)
        if amount is None:
            continue
        count += 1
        total += amount
    return count, total


def personal_code(db: DbSession, member_id: object) -> str | None:
    """Return the personal scope code of one member.

    Returns:
        The code, or None when the member has no personal scope.
    """
    stmt = select(Scope.code).where(Scope.member_id == member_id, Scope.kind == "personal")
    found = db.scalar(stmt)
    if isinstance(found, str):
        return found
    return None


def share_bp(db: DbSession, member_id: object, day: date) -> int:
    """Return the member's joint share in force on `day`.

    Returns:
        Basis points, or zero when no share is stored.
    """
    stmt = (
        select(ScopeShare.share_bp)
        .join(Scope, Scope.id == ScopeShare.scope_id)
        .where(
            Scope.kind == "joint",
            ScopeShare.member_id == member_id,
            ScopeShare.valid_from <= day,
        )
        .order_by(ScopeShare.valid_from.desc())
        .limit(1)
    )
    found = db.scalar(stmt)
    if isinstance(found, int) and not isinstance(found, bool):
        return found
    return 0


def category_labels(db: DbSession) -> dict[str, dict[str, str]]:
    """Return the bilingual label of each category code.

    Returns:
        Labels keyed by category code.
    """
    found: dict[str, dict[str, str]] = {}
    for code, label in db.execute(select(Category.code, Category.label)):
        found[str(code)] = _strings(label)
    return found


def _slice(row: tuple[object, ...]) -> Slice | None:
    """Build one slice from a joined row.

    Returns:
        The slice, or None when the row is not usable.
    """
    if len(row) != _WIDTH:
        return None
    day = row[0]
    amount = row[1]
    if not isinstance(day, date) or isinstance(amount, bool) or not isinstance(amount, int):
        return None
    return _placed(day, amount, row[2:])


def _placed(day: date, amount: int, rest: Sequence[object]) -> Slice | None:
    """Place a checked amount into a month and scope.

    Returns:
        The slice, or None when the names are not text.
    """
    scope_kind, scope_code, code, kind, budget, legacy_name = rest
    if not isinstance(scope_code, str) or not isinstance(code, str):
        return None
    if not isinstance(kind, str) or not isinstance(budget, str):
        return None
    scope = "joint" if scope_kind == "joint" else scope_code
    return Slice(month_of(day), scope, kind, code, budget, _legacy(legacy_name), amount)


def _legacy(name: object) -> bool:
    """Return whether the old sheets totalled this category.

    Returns:
        True for a legacy expense column.
    """
    if not isinstance(name, str):
        return False
    kind = classify(name)
    if kind is None:
        return False
    return kind.legacy


def _pending_amount(parsed: object, start: date, end: date) -> int | None:
    """Return a staged amount when its value date is inside the period.

    Returns:
        The amount, or None when the row is outside the period or unreadable.
    """
    if not isinstance(parsed, dict):
        return None
    day = _day(parsed.get("value_date"))
    amount = parsed.get("amount_minor")
    if day is None or not start <= day <= end:
        return None
    if isinstance(amount, bool) or not isinstance(amount, int):
        return None
    return amount


def _day(value: object) -> date | None:
    """Read an ISO date.

    Returns:
        The day, or None when the text is not a date.
    """
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _strings(label: object) -> dict[str, str]:
    """Keep the language strings of a label.

    Returns:
        The pt-PT and en strings that are present.
    """
    if not isinstance(label, dict):
        return {}
    found: dict[str, str] = {}
    for key in ("pt-PT", "en"):
        value = label.get(key)
        if isinstance(value, str):
            found[key] = value
    return found
