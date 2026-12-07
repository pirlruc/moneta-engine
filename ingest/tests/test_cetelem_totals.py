"""Printed totals and registration for a synthetic card statement."""

from datetime import date

from moneta_ingest.cetelem_pdf import install, parse_cetelem_pdf
from moneta_ingest.synthetic_pdf import sample_statement
from moneta_ingest.upload import read_upload


def test_printed_totals_are_kept() -> None:
    """Totals are the labeled amounts on the statement."""
    totals = parse_cetelem_pdf(sample_statement()).card_statement
    assert totals is not None
    assert totals.previous_balance_minor == 10000
    assert totals.purchases_minor == -1050
    assert totals.payments_minor == 500
    assert totals.new_balance_minor == 9450
    assert totals.amount_debited_minor == 9450
    assert totals.cashback_reported_minor == 32


def test_statement_and_due_dates_are_kept() -> None:
    """The statement date and the due date are part of the card totals."""
    totals = parse_cetelem_pdf(sample_statement()).card_statement
    assert totals is not None
    assert totals.statement_date == date(2024, 1, 31)
    assert totals.due_date == date(2024, 2, 15)


def test_columns_follow_the_header_when_the_table_shifts() -> None:
    """Column edges come from the header words, so a shift still reads the rows."""
    statement = parse_cetelem_pdf(sample_statement(dx=80))
    assert [line.amount_minor for line in statement.lines] == [-1050, 500]


def test_upload_uses_the_registered_parser() -> None:
    """A registered PDF parser runs, and still does not register a ledger line."""
    install()
    statement = read_upload(sample_statement())
    assert statement.institution == "Cetelem"
    assert len(statement.lines) == 2
