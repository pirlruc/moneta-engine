"""Compare recomputed legacy totals with cached month cells."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from moneta.reports.columns import Slice, month_of
from moneta.reports.joint import joint_months
from moneta.reports.kinds import column_code
from moneta_contracts.fold import fold_label
from moneta_contracts.legacy import LegacyAnomaly
from moneta_ingest.legacy_grid import Grid
from moneta_ingest.legacy_rows import read_day, read_money

_MONTHS = frozenset({"ano-mes", "mes", "data"})


@dataclass(frozen=True)
class _Column:
    """One cached column."""

    index: int
    code: str


@dataclass(frozen=True)
class CachedAmount:
    """One cached month cell, in minor units."""

    month: date
    code: str
    amount_minor: int


def cached_lines(parts: Sequence[Slice], grids: Sequence[Grid]) -> tuple[str, ...]:
    """Compare cached cells with the legacy joint totals.

    Returns:
        One line per column, then how many headers were not columns.
    """
    found, unknown = _scan(grids)
    expected = _legacy(parts)
    return _summary(found, expected, unknown)


def _legacy(parts: Sequence[Slice]) -> dict[tuple[date, str], int]:
    """Index legacy spending, including the monthly total.

    Returns:
        Amounts keyed by month and column code.
    """
    found: dict[tuple[date, str], int] = {}
    for month in joint_months(parts, legacy=True):
        for code, amount in month.categories:
            found[month.month, code] = amount
        found[month.month, "total"] = month.total
    return found


def _summary(
    cells: Sequence[CachedAmount],
    expected: dict[tuple[date, str], int],
    unknown: int,
) -> tuple[str, ...]:
    """Count matches and the largest gap for each column.

    Returns:
        The lines.
    """
    lines = [_column(code, cells, expected) for code in sorted({cell.code for cell in cells})]
    lines.append(f"cached unknown {unknown}")
    return tuple(lines)


def _column(
    code: str,
    cells: Sequence[CachedAmount],
    expected: dict[tuple[date, str], int],
) -> str:
    """Summarise one column.

    Returns:
        The line.
    """
    rows = tuple(cell for cell in cells if cell.code == code)
    equal = sum(1 for cell in rows if _gap(cell, expected) == 0)
    widest = max(_gap(cell, expected) for cell in rows)
    return f"cached {code} compared {len(rows)} equal {equal} max_diff {widest}"


def _gap(cell: CachedAmount, expected: dict[tuple[date, str], int]) -> int:
    """Return the absolute difference from the recomputed amount.

    Returns:
        The gap. A missing month counts as zero.
    """
    return abs(cell.amount_minor - expected.get((cell.month, cell.code), 0))


def _scan(grids: Sequence[Grid]) -> tuple[tuple[CachedAmount, ...], int]:
    """Read every month grid.

    Returns:
        The cells, and how many header labels were not columns.
    """
    found: list[CachedAmount] = []
    unknown = 0
    for grid in grids:
        added, skipped = _grid(grid)
        found.extend(added)
        unknown += skipped
    return tuple(found), unknown


def _grid(grid: Grid) -> tuple[tuple[CachedAmount, ...], int]:
    """Read the first month table on one sheet.

    Returns:
        The cells and the unknown-header count.
    """
    for index, row in enumerate(grid.rows):
        columns, month_at, skipped = _header(row)
        if month_at is None:
            continue
        body = grid.rows[index + 1 :]
        return _body(body, month_at, columns), skipped
    return (), 0


def _header(row: tuple[object, ...]) -> tuple[tuple[_Column, ...], int | None, int]:
    """Find a month column and the category columns beside it.

    Returns:
        The columns, the month index, and unknown headers. An ordinary row
        contributes none of these.
    """
    columns: list[_Column] = []
    month_at: int | None = None
    unknown = 0
    for index, cell in enumerate(row):
        text = cell if isinstance(cell, str) else ""
        if fold_label(text) in _MONTHS:
            month_at = index
        elif text.strip():
            code = column_code(text)
            if code is None:
                unknown += 1
            else:
                columns.append(_Column(index, code))
    if month_at is None or not columns:
        return (), None, 0
    return tuple(columns), month_at, unknown


def _body(
    rows: Sequence[tuple[object, ...]],
    month_at: int,
    columns: Sequence[_Column],
) -> tuple[CachedAmount, ...]:
    """Read rows until the month cell is blank or not a month.

    Returns:
        The cells.
    """
    found: list[CachedAmount] = []
    for row in rows:
        month = _month(row, month_at)
        if month is None:
            break
        found.extend(_amounts(row, month, columns))
    return tuple(found)


def _amounts(
    row: tuple[object, ...],
    month: date,
    columns: Sequence[_Column],
) -> tuple[CachedAmount, ...]:
    """Read the numeric cells of one month.

    Returns:
        The cells that were amounts.
    """
    found: list[CachedAmount] = []
    for column in columns:
        amount = _amount(row, column.index)
        if amount is not None:
            found.append(CachedAmount(month, column.code, amount))
    return tuple(found)


def _month(row: tuple[object, ...], index: int) -> date | None:
    """Read a month cell.

    Returns:
        The first day of that month, or None when the cell is not a month.
    """
    if index >= len(row):
        return None
    value = row[index]
    named = _year_month(value)
    if named is not None:
        return named
    parsed = read_day(value, "cached", 1)
    if isinstance(parsed, date):
        return month_of(parsed)
    return None


def _year_month(value: object) -> date | None:
    """Read `YYYY-MM`.

    Returns:
        The month, or None when the text is not that form.
    """
    if not isinstance(value, str) or len(value) != 7 or value[4] != "-":
        return None
    year, month = value[:4], value[5:]
    if not year.isdigit() or not month.isdigit():
        return None
    number = int(month)
    year_n = int(year)
    if not 1 <= number <= 12 or not 2000 <= year_n <= 2100:
        return None
    return date(year_n, number, 1)


def _amount(row: tuple[object, ...], index: int) -> int | None:
    """Read one cached amount.

    Returns:
        Minor units, or None when the cell is blank or not an amount.
    """
    if index >= len(row):
        return None
    value = row[index]
    if value is None or value == "":
        return None
    parsed = read_money(value, "cached", 1)
    if isinstance(parsed, LegacyAnomaly):
        return None
    return parsed
