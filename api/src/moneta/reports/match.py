"""Find, for each cached column of the old sheets, the recomputed figure it equals.

The columns are matched by their values, so no header word is read except the
month column. A column is named by its sheet and letter.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from moneta.reports.columns import month_of
from moneta.reports.series import Series
from moneta_contracts.fold import fold_label
from moneta_ingest.legacy_grid import Grid
from moneta_ingest.legacy_layout import CARTAO, CASHBACK_SHEET, CONTA, JOINT_SHEET, LEVANTAMENTO
from moneta_ingest.legacy_rows import as_day, chars, exact_cents

_MONTH = "ano-mes"
_JOINT_COLUMNS = range(3, 19)
_MEMBER_COLUMNS = range(2, 23)
_HEADER_ROWS = 40
_NOT_MEMBER = frozenset(
    fold_label(name)
    for name in (
        *CONTA.sheets,
        *LEVANTAMENTO.sheets,
        *CARTAO.sheets,
        CASHBACK_SHEET,
        JOINT_SHEET,
    )
)
Cached = dict[date, Decimal]


@dataclass(frozen=True)
class _Sheet:
    """A sheet with cached months: its printed name, header position, and columns."""

    name: str
    grid: Grid
    header: int
    month: int
    columns: range


@dataclass(frozen=True)
class Column:
    """The best figure for one column, and in how many months it is equal."""

    sheet: str
    letter: str
    series: str
    months: int
    equal: int


def match_lines(grids: Sequence[Grid], series: dict[str, Series]) -> tuple[str, ...]:
    """Compare every cached column with every recomputed figure.

    Returns:
        One line per column, the sheets that were not found, and whether all are equal.
    """
    sheets = _sheets(grids)
    columns = [column for sheet in sheets for column in _columns(sheet, series)]
    found = {sheet.name for sheet in sheets}
    missing = [name for name in (JOINT_SHEET, "member") if name not in found]
    lines = [
        f"parity {item.sheet} {item.letter} {item.series} months {item.months} equal {item.equal}"
        for item in columns
    ]
    lines.extend(f"parity {name} no_month_header" for name in missing)
    lines.append(f"totals_match {_verdict(columns, missing)}")
    return tuple(lines)


def _verdict(columns: Sequence[Column], missing: Sequence[str]) -> str:
    """Say whether every sheet was found and every column agrees in every month.

    Returns:
        `yes` or `no`.
    """
    agreed = all(item.equal == item.months for item in columns)
    return "yes" if columns and agreed and not missing else "no"


def _sheets(grids: Sequence[Grid]) -> list[_Sheet]:
    """Find the settlement sheet and the member sheets.

    Returns:
        The sheets that have a month column.
    """
    found: list[_Sheet] = []
    members = 0
    for grid in grids:
        name = fold_label(grid.name)
        if name == fold_label(JOINT_SHEET):
            found.extend(_sheet(grid, JOINT_SHEET, _JOINT_COLUMNS, ""))
        elif name not in _NOT_MEMBER:
            label = "member" if members == 0 else f"member{members + 1}"
            added = _sheet(grid, label, _MEMBER_COLUMNS, "recebido")
            members += len(added)
            found.extend(added)
    return found


def _sheet(grid: Grid, name: str, columns: range, word: str) -> list[_Sheet]:
    """Find the month header of one sheet. A member header also says what was received.

    Returns:
        The sheet, or nothing when there is no such header.
    """
    for index, row in enumerate(grid.rows[:_HEADER_ROWS]):
        folded = [fold_label(chars(cell)) for cell in row]
        if _MONTH in folded and any(text.startswith(word) for text in folded):
            return [_Sheet(name, grid, index, folded.index(_MONTH), columns)]
    return []


def _columns(sheet: _Sheet, series: dict[str, Series]) -> list[Column]:
    """Match the numeric columns of one sheet.

    Returns:
        The columns that hold a number.
    """
    rows = _months(sheet)
    found: list[Column] = []
    for index in sheet.columns:
        cached = _values(rows, index)
        if index != sheet.month and cached:
            found.append(_best(sheet.name, _letter(index), cached, series))
    return found


def _months(sheet: _Sheet) -> list[tuple[date, tuple[object, ...]]]:
    """Read the rows under the header until the month cell is not a month.

    Returns:
        The month and the row.
    """
    found: list[tuple[date, tuple[object, ...]]] = []
    for row in sheet.grid.rows[sheet.header + 1 :]:
        month = _month(row[sheet.month] if sheet.month < len(row) else None)
        if month is None:
            break
        found.append((month, row))
    return found


def _values(rows: Sequence[tuple[date, tuple[object, ...]]], index: int) -> Cached:
    """Read the numbers of one column, in cents.

    Returns:
        The amount by month.
    """
    found: Cached = {}
    for month, row in rows:
        cents = exact_cents(row[index]) if index < len(row) else None
        if cents is not None:
            found[month] = cents
    return found


def _best(sheet: str, letter: str, cached: Cached, series: dict[str, Series]) -> Column:
    """Choose the figure that equals the column in the most months, with either sign.

    A half cent is equal to either neighbouring cent.

    Returns:
        The match. A column of zeros is `zero`.
    """
    months = len(cached)
    if not any(cached.values()):
        return Column(sheet, letter, "zero", months, months)
    name, equal = max(
        (
            (name, _equal(cached, values, sign))
            for name, values in series.items()
            for sign in (1, -1)
        ),
        key=lambda item: item[1],
        default=("none", 0),
    )
    return Column(sheet, letter, name if equal else "none", months, equal)


def _equal(cached: Cached, values: Series, sign: int) -> int:
    """Count the months that agree within less than a cent.

    Returns:
        The number of months.
    """
    return sum(1 for month, cents in cached.items() if abs(cents - sign * values.get(month, 0)) < 1)


def _month(value: object) -> date | None:
    """Read a `YYYY-MM` or a date cell as a month.

    Returns:
        The first day of the month, or None.
    """
    day = as_day(_turned(value))
    if day is None or not 2000 <= day.year <= 2100:
        return None
    return month_of(day)


def _turned(value: object) -> object:
    """Rewrite a `YYYY-MM` cell as the first day of that month.

    Returns:
        `01-MM-YYYY` text, or the cell unchanged.
    """
    if isinstance(value, str) and len(value) == 7 and value[4] == "-":
        return f"01-{value[5:]}-{value[:4]}"
    return value


def _letter(index: int) -> str:
    """Return the column letter of a position.

    Returns:
        `A` for 0. The compared columns end before `Z`.
    """
    return chr(ord("A") + index)
