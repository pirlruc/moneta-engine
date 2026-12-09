"""Read confirmed amounts for the dashboard, annual history, and trends."""

from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.models import (
    Allocation,
    AllocationTag,
    CashbackEntry,
    CashbackProgram,
    Category,
    ImportBatch,
    Subcategory,
    Tag,
    Txn,
)
from moneta.reports.columns import month_of
from moneta.reports.figures import Spend

_LEDGER_END = date(2100, 12, 31)
_LEDGER_START = date(2000, 1, 1)
_TOP = 5


def spend_between(db: DbSession, start: date, end: date) -> tuple[Spend, ...]:
    """Return confirmed parts in the period.

    Returns:
        One row per allocation. Pending rows are not included.
    """
    stmt = (
        select(Txn.value_date, Category.kind, Category.code, Allocation.amount_minor)
        .join(Allocation, Allocation.txn_id == Txn.id)
        .join(Category, Category.id == Allocation.category_id)
        .where(Txn.value_date >= start, Txn.value_date <= end)
    )
    return tuple(_spend(day, kind, code, amount) for day, kind, code, amount in db.execute(stmt))


def spend_all(db: DbSession) -> tuple[Spend, ...]:
    """Return every confirmed part inside the ledger years.

    Returns:
        One row per allocation.
    """
    return spend_between(db, _LEDGER_START, _LEDGER_END)


def merchants_in(db: DbSession, start: date, end: date) -> tuple[dict[str, object], ...]:
    """Return the five largest expense merchants in the period.

    Returns:
        Merchant key and positive spending.
    """
    totals: dict[str, int] = {}
    stmt = (
        select(Txn.merchant_key, Allocation.amount_minor)
        .join(Allocation, Allocation.txn_id == Txn.id)
        .join(Category, Category.id == Allocation.category_id)
        .where(
            Txn.value_date >= start,
            Txn.value_date <= end,
            Category.kind == "expense",
        )
    )
    for key, amount in db.execute(stmt):
        totals[str(key)] = totals.get(str(key), 0) - int(amount)
    ordered = sorted(totals, key=lambda item: totals[item], reverse=True)
    return tuple({"merchant_key": key, "amount_minor": totals[key]} for key in ordered[:_TOP])


def recent_imports(db: DbSession) -> tuple[dict[str, object], ...]:
    """Return the five newest uploads.

    Returns:
        The id, the status, and the time.
    """
    stmt = select(ImportBatch.id, ImportBatch.status, ImportBatch.created_at).order_by(
        ImportBatch.created_at.desc()
    )
    rows = db.execute(stmt.limit(_TOP))
    return tuple(_import(batch_id, status, created) for batch_id, status, created in rows)


def cetelem_cashback(db: DbSession, start: date, end: date) -> int:
    """Sum Cetelem cashback in the period.

    Returns:
        The minor units, or zero when the programme is absent.
    """
    stmt = (
        select(CashbackEntry.cashback_minor)
        .join(CashbackProgram, CashbackProgram.id == CashbackEntry.program_id)
        .where(
            CashbackProgram.code == "cetelem",
            CashbackEntry.entry_date >= start,
            CashbackEntry.entry_date <= end,
        )
    )
    return sum(int(amount) for (amount,) in db.execute(stmt))


def trend_amounts(
    db: DbSession,
    dimension: str,
    key: str,
    start: date,
    end: date,
) -> dict[date, int]:
    """Sum one series by month. Spending is positive.

    Returns:
        The first of each month that has an amount.
    """
    totals: dict[date, int] = {}
    tags = _allocation_tags(db) if dimension == "tag" else {}
    for point in _points(db, start, end):
        if _match(dimension, key, point, tags):
            totals[point.month] = totals.get(point.month, 0) - point.amount
    return totals


def tag_totals(db: DbSession, start: date, end: date) -> tuple[dict[str, object], ...]:
    """Total each tag and the dates it spans.

    Returns:
        Name, kind, total, and the first and last value dates.
    """
    found: dict[str, _Tag] = {}
    stmt = (
        select(Tag.name, Tag.kind, Txn.value_date, Allocation.amount_minor)
        .join(AllocationTag, AllocationTag.tag_id == Tag.id)
        .join(Allocation, Allocation.id == AllocationTag.allocation_id)
        .join(Txn, Txn.id == Allocation.txn_id)
        .where(Txn.value_date >= start, Txn.value_date <= end)
    )
    for name, kind, day, amount in db.execute(stmt):
        _tag(found, str(name), str(kind), day, int(amount))
    return tuple(_tag_row(name, found[name]) for name in sorted(found))


def _spend(day: date, kind: str, code: str, amount: int) -> Spend:
    """One spend row.

    Returns:
        The row.
    """
    return Spend(month_of(day), kind, code, amount)


def _import(batch_id: UUID, status: str, created: datetime) -> dict[str, object]:
    """One upload row.

    Returns:
        The document.
    """
    return {"id": str(batch_id), "status": status, "created_at": created.isoformat()}


@dataclass(frozen=True)
class _Point:
    """One allocation the trend filter can accept."""

    month: date
    amount: int
    category: str
    subcategory: str
    beneficiary: str
    merchant: str
    allocation_id: UUID


def _points(db: DbSession, start: date, end: date) -> tuple[_Point, ...]:
    """Read the columns a trend can filter.

    Returns:
        One point per allocation in the period.
    """
    subs = _subcategory_codes(db)
    stmt = (
        select(
            Txn.value_date,
            Allocation.amount_minor,
            Category.code,
            Allocation.subcategory_id,
            Allocation.beneficiary_id,
            Txn.merchant_key,
            Allocation.id,
        )
        .join(Allocation, Allocation.txn_id == Txn.id)
        .join(Category, Category.id == Allocation.category_id)
        .where(Txn.value_date >= start, Txn.value_date <= end)
    )
    return tuple(_point(row, subs) for row in db.execute(stmt))


def _point(
    row: tuple[date, int, str, UUID | None, UUID | None, str, UUID],
    subs: dict[UUID, str],
) -> _Point:
    """One point.

    Returns:
        The point. A missing subcategory or beneficiary is an empty string.
    """
    day, amount, category, subcategory, beneficiary, merchant, allocation_id = row
    return _Point(
        month_of(day),
        amount,
        category,
        subs.get(subcategory, "") if subcategory is not None else "",
        str(beneficiary) if beneficiary is not None else "",
        merchant,
        allocation_id,
    )


def _match(
    dimension: str,
    key: str,
    point: _Point,
    tags: dict[UUID, tuple[str, ...]],
) -> bool:
    """Return whether one point belongs on the series.

    Returns:
        True when the dimension matches `key`.
    """
    if dimension == "category":
        return point.category == key
    if dimension == "subcategory":
        return point.subcategory == key
    if dimension == "tag":
        return key in tags.get(point.allocation_id, ())
    if dimension == "beneficiary":
        return point.beneficiary == key
    return point.merchant == key


def _allocation_tags(db: DbSession) -> dict[UUID, tuple[str, ...]]:
    """Tag names on each allocation.

    Returns:
        Names keyed by allocation id.
    """
    found: dict[UUID, list[str]] = {}
    stmt = select(AllocationTag.allocation_id, Tag.name).join(Tag, Tag.id == AllocationTag.tag_id)
    for allocation_id, name in db.execute(stmt):
        found.setdefault(allocation_id, []).append(str(name))
    return {key: tuple(names) for key, names in found.items()}


def _subcategory_codes(db: DbSession) -> dict[UUID, str]:
    """Subcategory codes.

    Returns:
        Codes keyed by id.
    """
    rows = db.execute(select(Subcategory.id, Subcategory.code))
    return dict(rows.all())


@dataclass
class _Tag:
    """A tag total while the rows are scanned."""

    kind: str
    total: int
    first: date
    last: date


def _tag(found: dict[str, _Tag], name: str, kind: str, day: date, amount: int) -> None:
    """Add one tagged amount."""
    bucket = found.setdefault(name, _Tag(kind, 0, day, day))
    bucket.total -= amount
    bucket.first = min(bucket.first, day)
    bucket.last = max(bucket.last, day)


def _tag_row(name: str, bucket: _Tag) -> dict[str, object]:
    """One tag total.

    Returns:
        The document.
    """
    return {
        "name": name,
        "kind": bucket.kind,
        "total_minor": bucket.total,
        "first": bucket.first.isoformat(),
        "last": bucket.last.isoformat(),
    }
