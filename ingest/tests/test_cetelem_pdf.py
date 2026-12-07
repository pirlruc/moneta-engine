"""Round-trip a synthetic card statement. The file is built in the test process."""

from datetime import date

from moneta_ingest.cetelem_pdf import parse_cetelem_pdf
from moneta_ingest.synthetic_pdf import sample_statement


def test_statement_names_the_period_and_the_card() -> None:
    """The period and the card hint come from the labeled lines."""
    statement = parse_cetelem_pdf(sample_statement())
    assert statement.parser == "cetelem_pdf"
    assert statement.institution == "Cetelem"
    assert statement.account_hint == "0000"
    assert statement.period_start == date(2024, 1, 1)
    assert statement.period_end == date(2024, 1, 31)


def test_first_movement_keeps_the_printed_sign_and_cashback() -> None:
    """A purchase is negative and its cashback is the printed cell."""
    first = parse_cetelem_pdf(sample_statement()).lines[0]
    assert first.description == "COMPRA LOJA TESTE"
    assert first.amount_minor == -1050
    assert first.cashback_minor == 32
    assert first.booking_date == date(2024, 1, 2)
    assert first.value_date == date(2024, 1, 2)


def test_second_movement_has_no_cashback_cell() -> None:
    """A line with an empty cashback column leaves that amount unset."""
    second = parse_cetelem_pdf(sample_statement()).lines[1]
    assert second.description == "DEVOLUCAO LOJA TESTE"
    assert second.amount_minor == 500
    assert second.cashback_minor is None
