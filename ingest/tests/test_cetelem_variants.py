"""Card statements with no movement, or with a foreign amount, whose form no real line shows."""

from decimal import Decimal

import pytest

from moneta_ingest.cetelem_pdf import parse_cetelem_pdf
from moneta_ingest.synthetic_pdf import movement, statement_of


def test_a_statement_without_movements_keeps_the_opening_debt() -> None:
    """The new balance is the opening one."""
    statement = parse_cetelem_pdf(statement_of((), "100,00", "-"))
    assert statement.lines == []
    assert statement.card_statement is not None
    assert statement.card_statement.new_balance_minor == 10000
    assert statement.card_statement.cashback_reported_minor == 0


def test_a_foreign_amount_is_read_when_its_cells_parse() -> None:
    """Currency, amount, and rate are kept together."""
    row = movement(
        "15/01/2024",
        "SERVICO FICTICIO",
        ("-", "20,00", "120,00"),
        foreign=("EUR/USD", "22,00", "1,1000"),
    )
    line = parse_cetelem_pdf(statement_of((row,), "120,00", "-")).lines[0]
    assert (line.original_amount_minor, line.original_currency) == (-2200, "USD")
    assert line.fx_rate == Decimal("1.1000")


@pytest.mark.parametrize(
    "foreign",
    [("US$", "22.00", "-"), ("US$", "22,00", "1,10"), ("USD", "22,00", "0,0")],
)
def test_an_unknown_foreign_form_keeps_the_euro_amount(foreign: tuple[str, str, str]) -> None:
    """No real line has shown the form, so another one does not refuse the file."""
    row = movement("15/01/2024", "SERVICO FICTICIO", ("-", "20,00", "120,00"), foreign=foreign)
    line = parse_cetelem_pdf(statement_of((row,), "120,00", "-")).lines[0]
    assert line.amount_minor == -2000
    assert (line.original_amount_minor, line.original_currency, line.fx_rate) == (None, None, None)
