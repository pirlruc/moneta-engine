"""Card-statement PDF parser. Amount signs are the signs printed on the page."""

import re
from datetime import date

from moneta_contracts.statements import CardStatementTotals, ParsedLine, ParsedStatement
from moneta_ingest.amounts import parse_minor
from moneta_ingest.days import parse_day
from moneta_ingest.errors import ParseError
from moneta_ingest.folding import fold_label
from moneta_ingest.pdf_lines import TextLine, group_lines
from moneta_ingest.pdf_words import read_document
from moneta_ingest.registry import register
from moneta_ingest.sniff import FileKind

_DAY = "%d-%m-%Y"
_DATE = re.compile(r"\d{2}-\d{2}-\d{4}")
_HINT = re.compile(r"cart[aã]o:\s*(\S+(?:\s+\S+)*)", re.IGNORECASE)
_STATEMENT = re.compile(r"data do extrato:\s*(\d{2}-\d{2}-\d{4})")
_DUE = re.compile(r"data limite de pagamento:\s*(\d{2}-\d{2}-\d{4})")
_PERIOD = re.compile(r"periodo:\s*(\d{2}-\d{2}-\d{4}) a (\d{2}-\d{2}-\d{4})")
_TITLES = ("data", "descricao", "montante")
_TOTALS = (
    ("saldo anterior", "previous_balance"),
    ("montante a debitar", "amount_debited"),
    ("total cashback", "cashback"),
    ("novo saldo", "new_balance"),
    ("compras", "purchases"),
    ("pagamentos", "payments"),
)


def install() -> None:
    """Register the card-statement parser for PDF uploads."""
    register(FileKind.PDF, parse_cetelem_pdf)


def parse_cetelem_pdf(data: bytes) -> ParsedStatement:
    """Parse one card statement. The ledger is not written.

    Returns:
        The statement and its printed totals.

    Raises:
        ParseError: The file is encrypted, has no text, or is not this layout.
    """
    document = read_document(data)
    if not document.words:
        raise ParseError("no_text_layer")
    lines = group_lines(document.words)
    _marker(lines)
    opened, closed, statement_date, due = _dates(lines)
    return ParsedStatement(
        parser="cetelem_pdf",
        institution="Cetelem",
        account_hint=_hint(lines),
        period_start=opened,
        period_end=closed,
        lines=_movements(lines),
        card_statement=_totals(lines, statement_date, due),
    )


def _marker(lines: list[TextLine]) -> None:
    """Require the institution word.

    Raises:
        ParseError: The word is absent.
    """
    for line in lines:
        if re.search(r"\bcetelem\b", fold_label(line.text())):
            return
    raise ParseError("layout_unrecognized")


def _hint(lines: list[TextLine]) -> str | None:
    """Read the card hint. The value is not logged.

    Returns:
        The hint, or None when the line is absent.

    Raises:
        ParseError: The hint is empty or longer than 64 characters.
    """
    for line in lines:
        found = _HINT.search(line.text())
        if found is None:
            continue
        value = " ".join(found.group(1).split())
        if not 1 <= len(value) <= 64:
            raise ParseError("layout_unrecognized", column="account")
        return value
    return None


def _dates(lines: list[TextLine]) -> tuple[date, date, date, date]:
    """Read the period, the statement date, and the due date.

    Returns:
        The period start, period end, statement date, and due date.
    """
    return (
        *_period(lines),
        _one_date(lines, _STATEMENT, "statement_date"),
        _one_date(lines, _DUE, "due_date"),
    )


def _one_date(lines: list[TextLine], pattern: re.Pattern[str], column: str) -> date:
    """Read one labeled date.

    Returns:
        The day.

    Raises:
        ParseError: The label is missing or the day is unreadable.
    """
    for line in lines:
        found = pattern.search(fold_label(line.text()))
        if found is None:
            continue
        return _day(found.group(1), column)
    raise ParseError("layout_unrecognized", column=column)


def _period(lines: list[TextLine]) -> tuple[date, date]:
    """Read the statement period.

    Returns:
        The start and end days.

    Raises:
        ParseError: The period is missing or unreadable.
    """
    for line in lines:
        folded = fold_label(line.text())
        if "periodo:" not in folded:
            continue
        found = _PERIOD.search(folded)
        if found is None:
            raise ParseError("bad_date", column="period")
        return _day(found.group(1), "period"), _day(found.group(2), "period")
    raise ParseError("layout_unrecognized", column="period")


def _day(text: str, column: str, row: int | None = None) -> date:
    """Parse a day or raise a date error.

    Returns:
        The day.

    Raises:
        ParseError: The day is unreadable or outside 2000–2100.
    """
    try:
        return parse_day(text, _DAY)
    except ValueError:
        raise ParseError("bad_date", row, column) from None


def _totals(lines: list[TextLine], statement_date: date, due: date) -> CardStatementTotals:
    """Read the printed totals.

    Returns:
        The totals, including the two dates.
    """
    found = _total_values(lines)
    return CardStatementTotals(
        previous_balance_minor=found["previous_balance"],
        purchases_minor=found["purchases"],
        payments_minor=found["payments"],
        new_balance_minor=found["new_balance"],
        amount_debited_minor=found["amount_debited"],
        cashback_reported_minor=found.get("cashback"),
        statement_date=statement_date,
        due_date=due,
    )


def _total_values(lines: list[TextLine]) -> dict[str, int]:
    """Collect the labeled amounts.

    Returns:
        Column name to minor units.

    Raises:
        ParseError: A required total is missing.
    """
    found: dict[str, int] = {}
    for label, column in _TOTALS:
        amount = _find_amount(lines, label, column)
        if amount is None and column != "cashback":
            raise ParseError("layout_unrecognized", column=column)
        if amount is not None:
            found[column] = amount
    return found


def _find_amount(lines: list[TextLine], label: str, column: str) -> int | None:
    """Read one labeled amount.

    Returns:
        The minor units, or None when the label is absent.

    Raises:
        ParseError: The label is present and the amount is unreadable.
    """
    prefix = f"{label}:"
    for line in lines:
        folded = fold_label(line.text())
        if not folded.startswith(prefix):
            continue
        try:
            return parse_minor(folded[len(prefix) :], decimal=",", thousands=".")
        except ValueError:
            raise ParseError("bad_amount", column=column) from None
    return None


def _movements(lines: list[TextLine]) -> list[ParsedLine]:
    """Read movement rows until a line has no date in the date column.

    Returns:
        The movements. Purchases keep the printed negative sign.

    Raises:
        ParseError: The movement header is missing.
    """
    header_at = _header_index(lines)
    if header_at is None:
        raise ParseError("layout_unrecognized", column="header")
    headers = _header_positions(lines[header_at])
    parsed: list[ParsedLine] = []
    for line in lines[header_at + 1 :]:
        movement = _movement(line, headers, len(parsed) + 1)
        if movement is None:
            break
        parsed.append(movement)
    return parsed


def _header_index(lines: list[TextLine]) -> int | None:
    """Find the movement header.

    Returns:
        The line index, or None.
    """
    for index, line in enumerate(lines):
        if set(_TITLES) <= _header_positions(line).keys():
            return index
    return None


def _header_positions(line: TextLine) -> dict[str, float]:
    """Map a header word to its left edge.

    Returns:
        The positions that are present.
    """
    found: dict[str, float] = {}
    for word in line.words:
        key = fold_label(word.text)
        if key in {"data", "descricao", "montante", "cashback"} and key not in found:
            found[key] = word.x0
    return found


def _movement(
    line: TextLine,
    headers: dict[str, float],
    row: int,
) -> ParsedLine | None:
    """Read one movement. A line that does not start with a date ends the table.

    Returns:
        The line, or None at the end of the table.

    Raises:
        ParseError: A dated row has an empty description or a bad amount.
    """
    buckets = _buckets(line, headers)
    booking = buckets.get("data", "")
    if not _DATE.fullmatch(booking):
        return None
    description = buckets.get("descricao", "")
    if description == "" or len(description) > 500:
        raise ParseError("layout_unrecognized", row, "description")
    return ParsedLine(
        row_no=row,
        booking_date=_day(booking, "booking_date", row),
        value_date=_day(booking, "booking_date", row),
        description=description,
        amount_minor=_required_amount(buckets.get("montante", ""), row, "amount"),
        currency="EUR",
        cashback_minor=_optional_amount(buckets.get("cashback", ""), row),
    )


def _buckets(line: TextLine, headers: dict[str, float]) -> dict[str, str]:
    """Assign each word to the header on its left.

    Returns:
        Column name to joined text.
    """
    grouped: dict[str, list[str]] = {}
    ordered = sorted(headers.items(), key=lambda item: item[1])
    for word in sorted(line.words, key=lambda item: item.x0):
        grouped.setdefault(_column(word.x0, ordered), []).append(word.text)
    return {name: " ".join(parts) for name, parts in grouped.items()}


def _column(x0: float, headers: list[tuple[str, float]]) -> str:
    """Pick the header whose left edge is the rightmost edge at or left of `x0`.

    Returns:
        The column name.
    """
    chosen = headers[0][0]
    for name, edge in headers:
        if edge <= x0 + 1:
            chosen = name
    return chosen


def _required_amount(text: str, row: int, column: str) -> int:
    """Read a required amount.

    Returns:
        The minor units.

    Raises:
        ParseError: The amount is empty or unreadable.
    """
    if text.strip() == "":
        raise ParseError("bad_amount", row, column)
    return _money(text, row, column)


def _optional_amount(text: str, row: int) -> int | None:
    """Read a cashback cell.

    Returns:
        The minor units, or None when the cell is empty.
    """
    if text.strip() == "":
        return None
    return _money(text, row, "cashback")


def _money(text: str, row: int, column: str) -> int:
    """Read a PT-formatted amount.

    Returns:
        The minor units.

    Raises:
        ParseError: The text is not an amount.
    """
    try:
        return parse_minor(text, decimal=",", thousands=".")
    except ValueError:
        raise ParseError("bad_amount", row, column) from None
