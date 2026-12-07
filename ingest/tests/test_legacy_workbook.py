"""Round-trip a synthetic legacy workbook. The file is built in the test process."""

from datetime import date
from pathlib import Path

from moneta_ingest.legacy_workbook import read
from moneta_ingest.synthetic_legacy import sample_workbook


def test_bank_rows_keep_text_dates_and_float_amounts() -> None:
    """A text date and a float amount become a ledger row in minor units."""
    book = read(sample_workbook())
    first = book.conta[0]
    assert first.booking_date == date(2024, 1, 2)
    assert first.value_date == date(2024, 1, 2)
    assert first.description == "COMPRA LOJA TESTE"
    assert first.amount_minor == -1050
    assert first.scope == "Conjunta"
    assert first.category == "Despesas Casa"
    assert first.detail == "Loja"


def test_serial_dates_and_grouped_amounts_round_trip() -> None:
    """A serial, a datetime, and a PT amount all become minor units."""
    second = read(sample_workbook()).conta[1]
    assert second.booking_date == date(2024, 1, 3)
    assert second.value_date == date(2024, 1, 2)
    assert second.amount_minor == -100
    assert second.scope == "Isolada - A"
    assert second.detail is None


def test_a_blank_row_ends_the_table() -> None:
    """A row after the first blank cell is not imported."""
    descriptions = [row.description for row in read(sample_workbook()).conta]
    assert descriptions == ["COMPRA LOJA TESTE", "COMPRA OUTRA LOJA"]
    assert "COMPRA DEPOIS" not in descriptions


def test_other_tables_round_trip() -> None:
    """Cash, card, cashback, and adjustment rows keep their columns."""
    book = read(sample_workbook())
    assert book.levantamento[0].amount_minor == 1000
    assert book.cartao[0].amount_minor == 123450
    assert book.cartao[0].settlement_date == date(2024, 1, 7)
    assert book.cashback[0].cashback_minor == 32
    assert book.cashback[0].programme == "Cetelem"
    assert book.adjustments[0].label == "Ajuste teste"
    assert book.adjustments[0].booking_date == date(2024, 1, 9)


def test_scopes_and_the_start_date_round_trip() -> None:
    """The scope list keeps the first start date."""
    book = read(sample_workbook())
    assert book.scopes == ["Conjunta", "Isolada - A"]
    assert book.start_date == date(2024, 1, 1)


def test_read_accepts_a_path(tmp_path: Path) -> None:
    """A path is read from disk and the bytes are not a repository file."""
    path = tmp_path / "legacy.xlsx"
    path.write_bytes(sample_workbook())
    assert read(path).scopes[0] == "Conjunta"
