"""The reader finds the tables where the household workbook keeps them."""

from datetime import date

import pytest

from moneta_ingest.legacy_workbook import read, survey
from moneta_ingest.synthetic_legacy import (
    Sheet,
    bank_row,
    bank_sheet,
    card_row,
    card_sheet,
    cash_row,
    cash_sheet,
    render,
    sample_workbook,
)


def test_every_table_is_read() -> None:
    """The header is the first row and several columns are read by position."""
    book = read(sample_workbook())
    assert book.conta[1].value_date == date(2024, 1, 2)
    assert book.levantamento[0].scope == "Conjunta"
    assert book.cartao[0].amount_minor == 999999
    assert book.cartao[0].settlement_date == date(2024, 1, 7)
    assert book.cashback[0].programme == "Cetelem"
    assert [(row.label, row.amount_minor) for row in book.adjustments] == [
        ("Ordenado Mensal Conjunto", 300000)
    ]


def test_a_number_is_a_description() -> None:
    """Two real descriptions are numbers."""
    rows = (bank_row(description=123456), bank_row(description=12.5))
    book = read(render((bank_sheet(rows),)))
    assert [row.description for row in book.conta] == ["123456", "12.5"]


def test_a_blank_row_does_not_end_a_table() -> None:
    """A row with values only further right is counted, and reading goes on."""
    stray = (None, None, None, None, None, None, 2024)
    book = read(render((cash_sheet((cash_row(), stray, cash_row())),)))
    assert len(book.levantamento) == 2
    assert [(item.row, item.code) for item in book.anomalies] == [(3, "blank_row")]


@pytest.mark.parametrize(
    "sheet",
    [cash_sheet((cash_row(amount=-1),)), card_sheet((card_row(amount=-1),))],
)
def test_money_back_is_negative_in_the_spend_tables(sheet: Sheet) -> None:
    """Spending is positive there, so a refund has the other sign and is kept."""
    book = read(render((sheet, bank_sheet((bank_row(),)))))
    assert [row.amount_minor for row in (*book.levantamento, *book.cartao)] == [-100]


def test_an_amount_with_a_longer_fraction_is_rounded_and_noted() -> None:
    """Some amounts are a computed share. The note counts only when the row is kept."""
    rows = (bank_row(amount=-1.005), bank_row(amount=2.0049), bank_row(amount=1.005, scope=""))
    book = read(render((bank_sheet(rows),)))
    assert [row.amount_minor for row in book.conta] == [-101, 200]
    assert [(item.row, item.code) for item in book.notes] == [
        (2, "rounded_amount"),
        (3, "rounded_amount"),
    ]


def test_an_unknown_scope_on_a_spend_row_is_refused() -> None:
    """The type column of the spend tables is the scope."""
    book = survey(render((cash_sheet((cash_row(), cash_row(scope="Outra"))),)))
    assert [(item.code, item.column) for item in book.anomalies] == [("unknown_scope", "Tipo")]


def test_a_sheet_wider_than_forty_columns_is_read() -> None:
    """The settlement sheet has forty columns."""
    wide = ("Conjunta", ("x",), ((*(None,) * 38, "Ordenado Mensal Conjunto", 2500),))
    assert read(render((wide,))).adjustments[0].amount_minor == 250000
