"""The movement table of a card statement.

The amounts have no sign. The balance says which way each line goes: it is the debt, so it
grows with a purchase and falls with a payment or a refund. A line where the balance says
neither, or both, is refused.
"""

import re
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from moneta_contracts.statements import ParsedLine
from moneta_ingest.amounts import parse_minor
from moneta_ingest.days import parse_day
from moneta_ingest.errors import ParseError
from moneta_ingest.folding import fold_label
from moneta_ingest.pdf_lines import TextLine
from moneta_ingest.pdf_words import Glyph

DATE = re.compile(r"\d{2}/\d{2}/\d{4}")
AMOUNT = re.compile(r"\d{1,3}(?:\.\d{3})*,\d{2}")
_DAY = "%d/%m/%Y"
_HEADER = frozenset({"data", "valor", "movimento", "cashback", "cambio"})
_OPENING = "valor em divida fecho extrato anterior"
_RATE = re.compile(r"\d{1,8},\d{1,6}")
_CURRENCY = re.compile(r"(?:EUR/)?([A-Z]{3})(?:/EUR)?")
# Offsets in points from the header words that open each column.
_DATE_WIDTH = 25
_SLACK = 5
_CASHBACK_WIDTH = 50
_AMOUNT_WIDTH = 34
# Lines of small text between the header and the first row.
_UNDER_HEADER = 2


@dataclass(frozen=True)
class Table:
    """The opening debt and the movements, in minor units."""

    opening_minor: int
    closing_minor: int
    lines: list[ParsedLine]


@dataclass(frozen=True)
class _Columns:
    """The left edges of the header words."""

    date: float
    cashback: float
    amount: float


@dataclass(frozen=True)
class _Cells:
    """The words of one row, by column."""

    booked: str
    valued: str
    description: str
    cashback: str
    foreign: tuple[str, ...]
    amount: str
    balance: str


def read_table(lines: list[TextLine]) -> Table:
    """Read the movement table, on every page that repeats its header.

    Returns:
        The opening debt, the closing debt, and the movements.

    Raises:
        ParseError: The header or the opening row is missing, or a row cannot be read.
    """
    rows = _rows(lines)
    first = _cells(*rows[0]) if rows else None
    if first is None or fold_label(first.description) != _OPENING:
        raise ParseError("layout_unrecognized", column="opening")
    opening = _amount(first.balance, 0, "opening")
    debt = opening
    parsed: list[ParsedLine] = []
    for number, (line, columns) in enumerate(rows[1:], start=1):
        movement, debt = _movement(_cells(line, columns), debt, number)
        parsed.append(movement)
    return Table(opening, debt, parsed)


def _rows(lines: list[TextLine]) -> list[tuple[TextLine, _Columns]]:
    """Collect the dated lines under each movement header.

    Returns:
        Each line with the columns of its page.

    Raises:
        ParseError: There is no movement header.
    """
    headers = [(index, found) for index, line in enumerate(lines) if (found := _columns(line))]
    if not headers:
        raise ParseError("layout_unrecognized", column="header")
    return [(line, columns) for index, columns in headers for line in _under(lines, index, columns)]


def _columns(line: TextLine) -> _Columns | None:
    """Recognize the movement header.

    Returns:
        The column edges, or None for another line.
    """
    words = sorted(line.words, key=lambda word: word.x0)
    edges: dict[str, list[float]] = {}
    for word in words:
        edges.setdefault(fold_label(word.text), []).append(word.x0)
    if not edges.keys() >= _HEADER:
        return None
    return _Columns(edges["data"][0], edges["cashback"][0], edges["movimento"][-1])


def _under(lines: list[TextLine], header: int, columns: _Columns) -> list[TextLine]:
    """Take the run of dated lines that follows a header.

    Returns:
        The lines, without the small text above them.
    """
    start = header + 1
    limit = min(start + _UNDER_HEADER, len(lines))
    while start < limit and not _dated(lines[start], columns):
        start += 1
    end = start
    while end < len(lines) and _dated(lines[end], columns):
        end += 1
    return lines[start:end]


def _dated(line: TextLine, columns: _Columns) -> bool:
    """Return whether the line starts with a date in the date column."""
    first = min(line.words, key=lambda word: word.x0)
    return first.x0 < columns.date + _DATE_WIDTH and DATE.fullmatch(first.text) is not None


def _cells(line: TextLine, columns: _Columns) -> _Cells:
    """Split a row into its columns.

    Returns:
        The words of each column.
    """
    words = [word for word in sorted(line.words, key=lambda item: item.x0) if word.text != "€"]
    valued, rest = _value_date(words[1:])
    cashback = columns.cashback - _SLACK
    foreign = columns.cashback + _CASHBACK_WIDTH
    amount = columns.amount - _SLACK
    balance = columns.amount + _AMOUNT_WIDTH
    return _Cells(
        booked=words[0].text,
        valued=valued,
        description=_joined(rest, 0, cashback),
        cashback=_joined(rest, cashback, foreign),
        foreign=tuple(word.text for word in rest if foreign <= word.x0 < amount),
        amount=_joined(rest, amount, balance),
        balance=_joined(rest, balance, float("inf")),
    )


def _value_date(words: list[Glyph]) -> tuple[str, list[Glyph]]:
    """Take the value date off the front. The description often touches it.

    Returns:
        The date, or an empty string when there is none, and the words after it.
    """
    found = DATE.match(words[0].text) if words else None
    if found is None:
        return "", words
    rest = replace(words[0], text=words[0].text[found.end() :])
    return found.group(), [rest, *words[1:]] if rest.text else words[1:]


def _joined(words: list[Glyph], start: float, end: float) -> str:
    """Return the words that begin inside a column."""
    return " ".join(word.text for word in words if start <= word.x0 < end)


def _movement(cells: _Cells, debt: int, row: int) -> tuple[ParsedLine, int]:
    """Build one movement and the debt after it.

    Returns:
        The line, with a purchase negative, and the new debt.

    Raises:
        ParseError: A cell is unreadable, or the balance does not give a sign.
    """
    amount = _amount(cells.amount, row, "amount")
    after = _amount(cells.balance, row, "balance")
    grows = after == debt + amount
    if grows == (after == debt - amount):
        raise ParseError("balance_mismatch", row, "balance")
    signed = -amount if grows else amount
    if cells.description == "" or len(cells.description) > 500:
        raise ParseError("layout_unrecognized", row, "description")
    original, currency, rate = _foreign(cells.foreign, -1 if grows else 1)
    line = ParsedLine(
        row_no=row,
        booking_date=_day(cells.booked, row, "booking_date"),
        value_date=_day(cells.valued, row, "value_date"),
        description=cells.description,
        amount_minor=signed,
        currency="EUR",
        original_amount_minor=original,
        original_currency=currency,
        fx_rate=rate,
        balance_after_minor=-after,
        cashback_minor=_cashback(cells.cashback, row),
    )
    return line, after


def _foreign(words: tuple[str, ...], sign: int) -> tuple[int | None, str | None, Decimal | None]:
    """Read currency, amount, and rate. No real line has shown their form, so it may not match.

    Returns:
        The three values, or three times None when the cells are dashes or another form.
    """
    values = [word for word in words if set(word) != {"-"}]
    if len(values) != 3:
        return None, None, None
    currency = _CURRENCY.fullmatch(values[0])
    if currency is None or not AMOUNT.fullmatch(values[1]) or not _RATE.fullmatch(values[2]):
        return None, None, None
    rate = Decimal(values[2].replace(",", "."))
    if rate <= 0:
        return None, None, None
    return sign * parse_minor(values[1], decimal=",", thousands="."), currency.group(1), rate


def _cashback(text: str, row: int) -> int | None:
    """Read a cashback cell.

    Returns:
        The minor units, or None for a dash.
    """
    if set(text) <= {"-"}:
        return None
    return _amount(text, row, "cashback")


def _amount(text: str, row: int, column: str) -> int:
    """Read an amount without a sign.

    Returns:
        The minor units.

    Raises:
        ParseError: The text is not such an amount.
    """
    if not AMOUNT.fullmatch(text):
        raise ParseError("bad_amount", row, column)
    return parse_minor(text, decimal=",", thousands=".")


def _day(text: str, row: int, column: str) -> date:
    """Read a date cell.

    Returns:
        The day.

    Raises:
        ParseError: The day is unreadable or out of range.
    """
    try:
        return parse_day(text, _DAY)
    except ValueError:
        raise ParseError("bad_date", row, column) from None
