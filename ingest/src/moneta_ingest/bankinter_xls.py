"""OLE2 workbook parser for one checking-account export layout."""

import re
import unicodedata
import zipfile
from datetime import date, datetime
from decimal import Decimal
from typing import Protocol, runtime_checkable

import xlrd

from moneta_contracts.statements import ParsedLine, ParsedStatement
from moneta_ingest.amounts import (
    minor_from_number,
    parse_fx,
    parse_minor,
    parse_or_none,
    parse_original,
)
from moneta_ingest.balances import balance_notes
from moneta_ingest.days import parse_day
from moneta_ingest.errors import ParseError
from moneta_ingest.registry import register
from moneta_ingest.sniff import FileKind

_CANON = (
    "Data Movimento",
    "Data Valor",
    "Descrição",
    "Transacção",
    "Montante",
    "Moeda",
    "Saldo",
    "Taxa Câmbio",
    "Data Taxa Câmbio",
)
_ACCOUNT = re.compile(r"Conta à Ordem:\s*([\d\s]+)")
_PERIOD = re.compile(r"(\d{2}-\d{2}-\d{4}) a (\d{2}-\d{2}-\d{4})")
_DAY = "%d-%m-%Y"


@runtime_checkable
class _Sheet(Protocol):
    """The sheet operations this parser uses."""

    @property
    def nrows(self) -> int:
        """Return the row count."""
        ...

    @property
    def ncols(self) -> int:
        """Return the column count."""
        ...

    def cell_value(self, row: int, col: int) -> object:
        """Return one cell value."""
        ...

    def cell_type(self, row: int, col: int) -> int:
        """Return one cell type code."""
        ...


def column_titles() -> tuple[str, ...]:
    """Return the export column titles in order.

    Returns:
        The nine titles.
    """
    return _CANON


def install() -> None:
    """Register the workbook parser for OLE2 uploads."""
    register(FileKind.XLS, parse_bankinter_xls)


def parse_bankinter_xls(data: bytes) -> ParsedStatement:
    """Parse one workbook. The ledger is not written.

    Returns:
        The statement, including balance warnings.

    Raises:
        ParseError: The workbook is not this layout, or a cell is unreadable.
    """
    sheet, datemode = _open(data)
    header = _find_header(sheet)
    if header is None:
        raise ParseError("layout_unrecognized")
    hint, opened, closed = _preamble(sheet, header[0])
    lines = _movements(sheet, header, datemode)
    return ParsedStatement(
        parser="bankinter_xls",
        institution="Bankinter",
        account_hint=hint,
        period_start=opened,
        period_end=closed,
        lines=lines,
        notes=balance_notes(lines),
    )


def _open(data: bytes) -> tuple[_Sheet, int]:
    """Open the first sheet whose title cell matches.

    Returns:
        The sheet and the workbook date mode.

    Raises:
        ParseError: The bytes are not a workbook or no sheet matches.
    """
    try:
        book = xlrd.open_workbook(file_contents=data)
    except (xlrd.XLRDError, TypeError, OSError, zipfile.BadZipFile):
        raise ParseError("layout_unrecognized") from None
    mode = getattr(book, "datemode", None)
    sheets = getattr(book, "sheets", None)
    if not isinstance(mode, int) or not callable(sheets):
        raise ParseError("layout_unrecognized")
    found = sheets()
    if not isinstance(found, list):
        raise ParseError("layout_unrecognized")
    for item in found:
        if isinstance(item, _Sheet) and _marker(item):
            return item, mode
    raise ParseError("layout_unrecognized")


def _marker(sheet: _Sheet) -> bool:
    """Return whether cell A2 is the institution name.

    Returns:
        True when the marker matches.
    """
    return sheet.nrows > 1 and _fold(sheet, 1, 0) == _label("Bankinter")


def _find_header(sheet: _Sheet) -> tuple[int, int] | None:
    """Search for the nine column titles.

    Returns:
        The row and the first column, or None.
    """
    for row in range(sheet.nrows):
        start = _header_at(sheet, row)
        if start is not None:
            return row, start
    return None


def _header_at(sheet: _Sheet, row: int) -> int | None:
    """Return the column where the titles begin, or None.

    Returns:
        The starting column, or None.
    """
    labels = [_fold(sheet, row, col) for col in range(sheet.ncols)]
    width = len(_CANON)
    for start in range(max(len(labels) - width + 1, 0)):
        window = labels[start : start + width]
        if tuple(window) == tuple(_label(item) for item in _CANON):
            return start
    return None


def _preamble(sheet: _Sheet, header_row: int) -> tuple[str | None, date | None, date | None]:
    """Read the account hint and the period from rows above the titles.

    Returns:
        The hint, the period start, and the period end.
    """
    hint: str | None = None
    opened: date | None = None
    closed: date | None = None
    for row in range(header_row):
        for col in range(sheet.ncols):
            hint, opened, closed = _notice(_text(sheet, row, col), hint, opened, closed)
    return hint, opened, closed


def _notice(
    text: str,
    hint: str | None,
    opened: date | None,
    closed: date | None,
) -> tuple[str | None, date | None, date | None]:
    """Keep the first account hint and the first period.

    Returns:
        The hint and the period seen so far.
    """
    if hint is None:
        found = _ACCOUNT.search(text)
        if found is not None and 0 < len(found.group(1).strip()) <= 64:
            hint = found.group(1).strip()
    if opened is None:
        period = _PERIOD.search(text)
        if period is not None:
            opened, closed = _span(period.group(1), period.group(2))
    return hint, opened, closed


def _span(start: str, end: str) -> tuple[date | None, date | None]:
    """Parse a period, ignoring a cell that is not two dates.

    Returns:
        The two days, or a pair of None.
    """
    try:
        return parse_day(start, _DAY), parse_day(end, _DAY)
    except ValueError:
        return None, None


def _movements(sheet: _Sheet, header: tuple[int, int], datemode: int) -> list[ParsedLine]:
    """Read movement rows until the first blank date cell.

    Returns:
        The lines in file order.
    """
    row, start = header
    lines: list[ParsedLine] = []
    for index in range(row + 1, sheet.nrows):
        if _blank(sheet, index, start):
            break
        lines.append(_movement(sheet, index, start, datemode))
    return lines


def _blank(sheet: _Sheet, row: int, col: int) -> bool:
    """Return whether the date cell ends the table.

    Returns:
        True when the cell is empty. A number is a date serial, not an end.
    """
    kind = sheet.cell_type(row, col)
    if kind in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
        return True
    if kind in (xlrd.XL_CELL_NUMBER, xlrd.XL_CELL_DATE):
        return False
    return _text(sheet, row, col) == ""


def _movement(sheet: _Sheet, row: int, start: int, datemode: int) -> ParsedLine:
    """Read one movement row.

    Returns:
        The parsed line.
    """
    original, original_currency = _original(sheet, row, start + 3)
    return ParsedLine(
        row_no=row + 1,
        booking_date=_day(sheet, row, start, datemode, "booking_date"),
        value_date=_day(sheet, row, start + 1, datemode, "value_date"),
        description=_description(sheet, row, start + 2),
        amount_minor=_required_minor(sheet, row, start + 4, "amount"),
        currency=_currency(sheet, row, start + 5),
        original_amount_minor=original,
        original_currency=original_currency,
        fx_rate=_rate(sheet, row, start + 7),
        balance_after_minor=_optional_minor(sheet, row, start + 6, "balance"),
    )


def _day(sheet: _Sheet, row: int, col: int, datemode: int, column: str) -> date:
    """Read a date cell.

    Returns:
        The day.

    Raises:
        ParseError: The cell is not a date in range.
    """
    try:
        return _day_value(sheet, row, col, datemode)
    except (ValueError, xlrd.XLDateError):
        raise ParseError("bad_date", row + 1, column) from None


def _day_value(sheet: _Sheet, row: int, col: int, datemode: int) -> date:
    """Return the day stored in a cell.

    Returns:
        The day.

    Raises:
        ValueError: The cell is empty or not a supported date.
    """
    kind = sheet.cell_type(row, col)
    if kind in (xlrd.XL_CELL_DATE, xlrd.XL_CELL_NUMBER):
        converted = xlrd.xldate_as_datetime(sheet.cell_value(row, col), datemode)
        if not isinstance(converted, datetime):
            raise ValueError("date")
        if not 2000 <= converted.year <= 2100:
            raise ValueError("date")
        return converted.date()
    return parse_day(_text(sheet, row, col), _DAY)


def _description(sheet: _Sheet, row: int, col: int) -> str:
    """Read a non-empty description.

    Returns:
        The description.

    Raises:
        ParseError: The cell is empty or longer than the line allows.
    """
    text = _text(sheet, row, col)
    if text == "" or len(text) > 500:
        raise ParseError("layout_unrecognized", row + 1, "description")
    return text


def _original(sheet: _Sheet, row: int, col: int) -> tuple[int | None, str | None]:
    """Read an optional original amount.

    Returns:
        The minor units and the currency, or a pair of None.
    """
    found = parse_or_none(_text(sheet, row, col), parse_original, row + 1, "original_amount")
    if found is None:
        return None, None
    return found


def _currency(sheet: _Sheet, row: int, col: int) -> str:
    """Read a three-letter currency.

    Returns:
        The currency code.

    Raises:
        ParseError: The cell is not a currency code.
    """
    text = _text(sheet, row, col)
    if len(text) != 3 or not text.isalpha() or text != text.upper():
        raise ParseError("bad_amount", row + 1, "currency")
    return text


def _rate(sheet: _Sheet, row: int, col: int) -> Decimal | None:
    """Read an optional exchange rate.

    Returns:
        The rate, or None.
    """
    return parse_or_none(_text(sheet, row, col), parse_fx, row + 1, "fx_rate")


def _required_minor(sheet: _Sheet, row: int, col: int, column: str) -> int:
    """Read a required amount.

    Returns:
        The minor units.

    Raises:
        ParseError: The cell is empty or not an amount.
    """
    minor = _optional_minor(sheet, row, col, column)
    if minor is None:
        raise ParseError("bad_amount", row + 1, column)
    return minor


def _optional_minor(sheet: _Sheet, row: int, col: int, column: str) -> int | None:
    """Read an optional amount.

    Returns:
        The minor units, or None when the cell is empty.

    Raises:
        ParseError: The cell is present and not an amount.
    """
    try:
        return _minor_value(sheet, row, col)
    except ValueError:
        raise ParseError("bad_amount", row + 1, column) from None


def _minor_value(sheet: _Sheet, row: int, col: int) -> int | None:
    """Return the minor units in a cell.

    Returns:
        The minor units, or None when the cell is empty.
    """
    kind = sheet.cell_type(row, col)
    if kind in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
        return None
    if kind == xlrd.XL_CELL_NUMBER:
        return minor_from_number(sheet.cell_value(row, col))
    text = _text(sheet, row, col)
    if text == "":
        return None
    return parse_minor(text, decimal=",", thousands=".")


def _text(sheet: _Sheet, row: int, col: int) -> str:
    """Return the trimmed text of a cell.

    Returns:
        The text, or an empty string.
    """
    value = sheet.cell_value(row, col)
    if isinstance(value, float):
        return ""
    return str(value).replace("\xa0", " ").strip()


def _fold(sheet: _Sheet, row: int, col: int) -> str:
    """Return the comparison form of a cell.

    Returns:
        The folded label.
    """
    return _label(_text(sheet, row, col))


def _label(text: str) -> str:
    """Fold a title the way the header search compares it.

    Returns:
        The folded title.
    """
    folded = unicodedata.normalize("NFKD", text).replace("\xa0", " ")
    return " ".join(folded.casefold().split())
