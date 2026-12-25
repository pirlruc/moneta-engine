"""Count the rows of a workbook. Only layout names, codes, and numbers are written."""

from collections import Counter
from collections.abc import Sequence

from moneta_contracts.legacy import LegacyAnomaly, LegacyWorkbook


def table_lines(book: LegacyWorkbook) -> tuple[str, ...]:
    """Return the rows read from each table, and how often each code appears.

    Returns:
        `table`, `code`, `note`, and `error` lines.
    """
    programmes = Counter(row.programme for row in book.cashback)
    lines = [
        f"table tbConta {len(book.conta)}",
        f"table tbLevantamento {len(book.levantamento)}",
        f"table tbCartão {len(book.cartao)}",
        *(f"table Cashback.{name} {count}" for name, count in sorted(programmes.items())),
        f"table Conjunta.reference {len(book.adjustments)}",
        f"table Ajuda {len(book.scopes)}",
    ]
    lines.extend(_coded("code", book.anomalies))
    lines.extend(_coded("note", book.notes))
    lines.extend(f"error {item.table} {item.column} {item.code}" for item in book.faults)
    return tuple(lines)


def _coded(kind: str, items: Sequence[LegacyAnomaly]) -> list[str]:
    """Count rows by table, column, and code.

    Returns:
        One line for each.
    """
    found = Counter((item.table, item.column or "-", item.code) for item in items)
    return [
        f"{kind} {table} {column} {code} {count}"
        for (table, column, code), count in sorted(found.items())
    ]
