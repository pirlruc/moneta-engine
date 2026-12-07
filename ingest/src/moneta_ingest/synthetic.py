"""Synthetic statements for tests. No bank file is read."""

from datetime import date

from moneta_contracts.statements import ParsedLine, ParsedStatement

_PHRASES = (
    "COMPRA 1234567.04 LOJA TESTE A LISB",
    "TRF SEPA DE LOJA - REF1",
    "TAXA DE CONVERSAO",
    "MERCADO",
)


def synthetic_line(row_no: int, phrase_index: int, amount_minor: int) -> ParsedLine:
    """Build one line from a fixed phrase.

    Returns:
        The line.
    """
    return ParsedLine(
        row_no=row_no,
        booking_date=date(2024, 1, 2),
        value_date=date(2024, 1, 3),
        description=_PHRASES[phrase_index % len(_PHRASES)],
        amount_minor=amount_minor,
        currency="EUR",
        balance_after_minor=1_000 + amount_minor,
    )


def synthetic_statement(rows: int) -> ParsedStatement:
    """Build a statement of `rows` lines.

    Returns:
        The statement.
    """
    lines = [synthetic_line(index + 1, index, -100 * (index + 1)) for index in range(rows)]
    return ParsedStatement(parser="synthetic", institution="Synthetic", lines=lines)
