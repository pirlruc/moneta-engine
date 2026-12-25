"""A synthetic card statement in the layout of the real ones, built in the test process."""

from datetime import date

from moneta_ingest.cetelem_pdf import install, parse_cetelem_pdf
from moneta_ingest.pdf_words import read_document
from moneta_ingest.synthetic_pdf import sample_statement
from moneta_ingest.upload import read_upload


def test_the_fixture_keeps_the_traps_of_the_layout() -> None:
    """Without them a test would not show that the reader copes with the real files."""
    document = read_document(sample_statement())
    words = [word.text for word in document.words]
    assert not any("cetelem" in word.casefold() for word in words)
    assert not any(word.startswith(("-", "+")) and len(word) > 1 for word in words)
    assert words.count("07/01/2024") == 2
    assert "PADARIAFICTICIA" in words and "-" in words
    assert "06/01/2024LOJA" in words and "05/01/2024Valor" in words
    assert document.pages == 2


def test_the_balance_gives_each_amount_its_sign() -> None:
    """A purchase makes the debt grow and is negative. A payment or refund is positive."""
    statement = parse_cetelem_pdf(sample_statement())
    assert [line.amount_minor for line in statement.lines] == [-123456, -1000, 130000, 456, -2000]
    assert [line.balance_after_minor for line in statement.lines] == [
        -133456,
        -134456,
        -4456,
        -4000,
        -6000,
    ]
    assert [line.cashback_minor for line in statement.lines] == [3704, 30, None, None, None]
    assert statement.account_hint is None


def test_the_value_date_is_split_from_the_description() -> None:
    """They touch in most rows, and stand apart in some."""
    lines = parse_cetelem_pdf(sample_statement()).lines
    assert [line.description for line in lines[:2]] == ["LOJA INVENTADA UM", "PADARIAFICTICIA"]
    assert lines[1].booking_date == lines[1].value_date == date(2024, 1, 7)
    assert lines[0].value_date == date(2024, 1, 6)


def test_the_totals_come_from_the_facts_and_the_rows() -> None:
    """Purchases and payments are summed; the debt, the due date, and the cashback are printed."""
    statement = parse_cetelem_pdf(sample_statement())
    assert (statement.period_start, statement.period_end) == (date(2024, 1, 5), date(2024, 2, 4))
    totals = statement.card_statement
    assert totals is not None
    assert totals.statement_date == date(2024, 2, 5)
    assert totals.due_date == date(2024, 2, 20)
    assert (totals.previous_balance_minor, totals.new_balance_minor) == (10000, 6000)
    assert (totals.purchases_minor, totals.payments_minor) == (-126456, 130456)
    assert (totals.amount_debited_minor, totals.cashback_reported_minor) == (3000, 3734)


def test_upload_uses_the_registered_parser() -> None:
    """A registered PDF parser runs, and still does not register a ledger line."""
    install()
    statement = read_upload(sample_statement())
    assert statement.institution == "Cetelem"
    assert len(statement.lines) == 5
