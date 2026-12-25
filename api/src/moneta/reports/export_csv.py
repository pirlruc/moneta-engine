"""A portable CSV of confirmed allocations. Pending rows are left out."""

import re
from collections.abc import Iterator
from datetime import date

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


# A spreadsheet reads a cell as a formula when it starts with one of these signs, also behind
# blanks or quotes, and also after a character that another locale splits on. A run of blanks
# stops at a tab or a line break: each of those starts a match of its own, so the time is linear.
_FORMULA = re.compile(r"""(^|[;,\t\r\n])(?=[^\S\t\r\n]*(?:["'][^\S\t\r\n]*)*[=+\-@＝＋－＠])""")


def safe_text(text: str) -> str:
    """Put an apostrophe before anything a spreadsheet would run as a formula.

    Returns:
        The text a spreadsheet shows as text. Other text is unchanged.
    """
    marked = _FORMULA.sub(r"\1'", text)
    if marked[:1] in ("\t", "\r", "\n"):
        return "'" + marked
    return marked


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
    lines = [_line(_HEADERS[lang], delimiter)]
    lines.extend(_line(row, delimiter) for row in _rows(db, start, end, lang, decimal))
    return "\r\n".join(lines) + "\r\n"


def _line(cells: tuple[str, ...], delimiter: str) -> str:
    """Join one CSV record.

    Returns:
        The record, without the line break.
    """
    return delimiter.join(_quote(cell, delimiter) for cell in cells)


def _quote(text: str, delimiter: str) -> str:
    """Quote a cell that contains the delimiter or a line break.

    Returns:
        The cell text.
    """
    if _plain(text, delimiter):
        return text
    return '"' + text.replace('"', '""') + '"'


def _plain(text: str, delimiter: str) -> bool:
    """A cell needs no quotes.

    Returns:
        True when the text is safe as written.
    """
    return delimiter not in text and '"' not in text and "\n" not in text and "\r" not in text


def _rows(
    db: DbSession,
    start: date,
    end: date,
    lang: str,
    decimal: str,
) -> Iterator[tuple[str, ...]]:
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
) -> tuple[str, ...]:
    """One allocation as cells.

    Returns:
        Dates, names, the formatted amount, and labels.
    """
    return (
        str(row[0]),
        str(row[1]),
        safe_text(_note(row[2])),
        safe_text(_note(row[3])),
        safe_text(_note(row[4])),
        _money(row[5], decimal),
        safe_text(_note(row[6])),
        safe_text(_label(row[7], lang)),
        safe_text(_label(row[8], lang)),
        safe_text(_label(row[9], lang)),
        safe_text(tags.get(row[11], "")),
        safe_text(_note(row[10])),
    )


def _note(value: object) -> str:
    """A text cell.

    Returns:
        The text, or an empty string.
    """
    if isinstance(value, str):
        return value
    return ""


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
