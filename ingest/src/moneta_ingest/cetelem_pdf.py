"""Card-statement PDF parser.

The issuer's name is a picture, so the file is recognized by its movement header and opening
row. The account number is not read: nothing stores it.
"""

from datetime import date

from moneta_contracts.statements import CardStatementTotals, ParsedStatement
from moneta_ingest.amounts import parse_minor
from moneta_ingest.cetelem_table import AMOUNT, DATE, Table, read_table
from moneta_ingest.days import parse_day
from moneta_ingest.errors import ParseError
from moneta_ingest.folding import fold_label
from moneta_ingest.pdf_lines import TextLine, group_lines
from moneta_ingest.pdf_words import Glyph, read_document
from moneta_ingest.registry import register
from moneta_ingest.sniff import FileKind

_DAY = "%d/%m/%Y"
_STATEMENT = ("data emissao extrato",)
_PERIOD = ("periodo extrato atual",)
_PAYMENT = ("data de pagamento", "valor total a pagar")
_DEBT = ("limite", "saldo disponivel", "saldo em divida")
# The cashback total has no label of its own in the text. It is the amount that begins about
# here, up to two lines under the last heading of the payment mode.
_CASHBACK = "modalidade de pagamento"
_CASHBACK_X = (157, 217)
_CASHBACK_UNDER = 2


def install() -> None:
    """Register the card-statement parser for PDF uploads."""
    register(FileKind.PDF, parse_cetelem_pdf)


def parse_cetelem_pdf(data: bytes) -> ParsedStatement:
    """Parse one card statement. The ledger is not written.

    Returns:
        The statement and its totals. A purchase is negative, a payment or refund positive.

    Raises:
        ParseError: The file is encrypted, has no text, is not this layout, or its figures
            do not agree with each other.
    """
    document = read_document(data)
    if not document.words:
        raise ParseError("no_text_layer")
    lines = group_lines(document.words)
    table = read_table(lines)
    opened, closed = _dates(_labelled(lines, _PERIOD, "period"), 2, "period")
    return ParsedStatement(
        parser="cetelem_pdf",
        institution="Cetelem",
        period_start=opened,
        period_end=closed,
        lines=table.lines,
        card_statement=_totals(lines, table),
    )


def _totals(lines: list[TextLine], table: Table) -> CardStatementTotals:
    """Read the printed figures and check them against the movements.

    Returns:
        The totals. Purchases and payments are sums of the lines; they are not printed.
    """
    _check_debt(lines, table)
    payment = _below(lines, _PAYMENT, "due_date")
    statement = _labelled(lines, _STATEMENT, "statement_date")
    amounts = [line.amount_minor for line in table.lines]
    return CardStatementTotals(
        previous_balance_minor=table.opening_minor,
        purchases_minor=sum(amount for amount in amounts if amount < 0),
        payments_minor=sum(amount for amount in amounts if amount > 0),
        new_balance_minor=table.closing_minor,
        amount_debited_minor=_last_amount(payment, "amount_debited"),
        cashback_reported_minor=_checked_cashback(lines, table),
        statement_date=_dates(statement, 1, "statement_date")[0],
        due_date=_dates(payment, 1, "due_date")[0],
    )


def _check_debt(lines: list[TextLine], table: Table) -> None:
    """Require the printed debt to be the last balance of the table.

    Raises:
        ParseError: They differ, so the table was not read as printed.
    """
    printed = _last_amount(_below(lines, _DEBT, "new_balance"), "new_balance")
    if printed != table.closing_minor:
        raise ParseError("balance_mismatch", column="new_balance")


def _checked_cashback(lines: list[TextLine], table: Table) -> int:
    """Require the printed cashback total to be the sum of the rows.

    Returns:
        The total.

    Raises:
        ParseError: They differ.
    """
    printed = _cashback_total(_under_payment_mode(lines))
    if printed != sum(line.cashback_minor or 0 for line in table.lines):
        raise ParseError("bad_amount", column="cashback_total")
    return printed


def _index(lines: list[TextLine], labels: tuple[str, ...], column: str) -> int:
    """Find the line that holds every label.

    Returns:
        Its position.

    Raises:
        ParseError: No line holds them.
    """
    for index, line in enumerate(lines):
        folded = fold_label(line.text())
        if all(label in folded for label in labels):
            return index
    raise ParseError("layout_unrecognized", column=column)


def _labelled(lines: list[TextLine], labels: tuple[str, ...], column: str) -> TextLine:
    """Return the line that holds the labels."""
    return lines[_index(lines, labels, column)]


def _below(lines: list[TextLine], labels: tuple[str, ...], column: str) -> TextLine:
    """Return the line under the one that holds the labels.

    Returns:
        The line, or an empty one when the labels are on the last line.
    """
    index = _index(lines, labels, column)
    return next(iter(lines[index + 1 : index + 2]), TextLine(()))


def _dates(line: TextLine, count: int, column: str) -> list[date]:
    """Read the first dates of a line. More text may follow them.

    Returns:
        Exactly `count` days.

    Raises:
        ParseError: There are fewer, or one is out of range.
    """
    words = sorted(line.words, key=lambda word: word.x0)
    found = [word.text for word in words if DATE.fullmatch(word.text)][:count]
    if len(found) < count:
        raise ParseError("layout_unrecognized", column=column)
    try:
        return [parse_day(text, _DAY) for text in found]
    except ValueError:
        raise ParseError("bad_date", column=column) from None


def _last_amount(line: TextLine, column: str) -> int:
    """Read the rightmost amount of a line.

    Returns:
        The minor units.

    Raises:
        ParseError: The line has no amount.
    """
    words = sorted(line.words, key=lambda word: word.x0)
    found = [word.text for word in words if AMOUNT.fullmatch(word.text)]
    if not found:
        raise ParseError("bad_amount", column=column)
    return parse_minor(found[-1], decimal=",", thousands=".")


def _under_payment_mode(lines: list[TextLine]) -> list[Glyph]:
    """Collect the words under the last heading of the payment mode.

    Returns:
        The words of the lines that may hold the cashback total.

    Raises:
        ParseError: There is no such heading.
    """
    found = [index for index, line in enumerate(lines) if _CASHBACK in fold_label(line.text())]
    if not found:
        raise ParseError("layout_unrecognized", column="cashback_total")
    start = found[-1] + 1
    return [word for line in lines[start : start + _CASHBACK_UNDER] for word in line.words]


def _cashback_total(words: list[Glyph]) -> int:
    """Read the printed cashback total.

    Returns:
        The minor units. A dash is zero.

    Raises:
        ParseError: There is no amount and no dash where the total stands.
    """
    low, high = _CASHBACK_X
    for word in words:
        if low <= word.x0 <= high:
            if word.text == "-":
                return 0
            if AMOUNT.fullmatch(word.text):
                return parse_minor(word.text, decimal=",", thousands=".")
    raise ParseError("bad_amount", column="cashback_total")
