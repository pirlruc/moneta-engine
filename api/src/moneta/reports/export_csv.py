"""A portable CSV of confirmed allocations. Pending rows are left out."""

import csv
from collections.abc import Iterator
from datetime import date
from io import StringIO

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.models import Account, Allocation, AllocationTag, Category, Scope, Subcategory, Tag, Txn

_HEADERS = {
    "en": (
        "value_date",
        "booking_date",
        "account",
        "description",
        "merchant",
        "amount",
        "currency",
        "scope",
        "category",
        "subcategory",
        "tags",
        "note",
    ),
    "pt-PT": (
        "data_valor",
        "data_movimento",
        "conta",
        "descricao",
        "comerciante",
        "montante",
        "moeda",
        "ambito",
        "categoria",
        "subcategoria",
        "etiquetas",
        "nota",
    ),
}


def format_money(amount: int, decimal: str) -> str:
    """Format minor units with two decimal places.

    Returns:
        The text. The sign is preserved.
    """
    sign = "-" if amount < 0 else ""
    body = abs(amount)
    return f"{sign}{body // 100}{decimal}{body % 100:02d}"


def export_csv(db: DbSession, start: date, end: date, lang: str, dialect: str) -> str:
    """Render confirmed allocations in the period.

    Returns:
        The CSV text, including the header.
    """
    decimal = "," if dialect == "excel-pt" else "."
    delimiter = ";" if dialect == "excel-pt" else ","
    buffer = StringIO()
    writer = csv.writer(buffer, delimiter=delimiter, lineterminator="\r\n")
    writer.writerow(_HEADERS[lang])
    for row in _rows(db, start, end, lang, decimal):
        writer.writerow(row)
    return buffer.getvalue()


def _rows(
    db: DbSession,
    start: date,
    end: date,
    lang: str,
    decimal: str,
) -> Iterator[tuple[object, ...]]:
    """Yield one CSV row per allocation.

    Yields:
        The cells.
    """
    tags = _tags(db)
    stmt = (
        select(
            Txn.value_date,
            Txn.booking_date,
            Account.name,
            Txn.description_raw,
            Txn.merchant_key,
            Allocation.amount_minor,
            Txn.currency,
            Scope.label,
            Category.label,
            Subcategory.label,
            Allocation.note,
            Allocation.id,
        )
        .join(Allocation, Allocation.txn_id == Txn.id)
        .join(Account, Account.id == Txn.account_id)
        .join(Scope, Scope.id == Allocation.scope_id)
        .join(Category, Category.id == Allocation.category_id)
        .outerjoin(Subcategory, Subcategory.id == Allocation.subcategory_id)
        .where(Txn.value_date >= start, Txn.value_date <= end)
        .order_by(Txn.value_date, Allocation.position)
    )
    for row in db.execute(stmt):
        yield _cells(row, tags, lang, decimal)


def _cells(
    row: tuple[object, ...],
    tags: dict[object, str],
    lang: str,
    decimal: str,
) -> tuple[object, ...]:
    """One allocation as cells.

    Returns:
        Dates, names, the formatted amount, and labels.
    """
    return (
        str(row[0]),
        str(row[1]),
        row[2],
        row[3],
        row[4],
        _money(row[5], decimal),
        row[6],
        _label(row[7], lang),
        _label(row[8], lang),
        _label(row[9], lang),
        tags.get(row[11], ""),
        row[10] or "",
    )


def _money(value: object, decimal: str) -> str:
    """Format an amount cell.

    Returns:
        An empty string when the cell is not an amount.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return ""
    return format_money(value, decimal)


def _tags(db: DbSession) -> dict[object, str]:
    """Join tag names for each allocation.

    Returns:
        A comma-separated list keyed by allocation id.
    """
    found: dict[object, list[str]] = {}
    stmt = select(AllocationTag.allocation_id, Tag.name).join(Tag, Tag.id == AllocationTag.tag_id)
    for allocation_id, name in db.execute(stmt):
        found.setdefault(allocation_id, []).append(str(name))
    return {key: ",".join(sorted(names)) for key, names in found.items()}


def _label(value: object, lang: str) -> str:
    """Pick one language from a label.

    Returns:
        The text, or an empty string when the label is missing.
    """
    if not isinstance(value, dict):
        return ""
    chosen = value.get(lang)
    if isinstance(chosen, str) and chosen:
        return chosen
    fallback = value.get("pt-PT")
    if isinstance(fallback, str):
        return fallback
    return ""
