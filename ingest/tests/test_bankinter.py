"""Synthetic checking-account workbooks. No personal file is read."""

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from moneta_ingest.bankinter_xls import install, parse_bankinter_xls
from moneta_ingest.errors import ParseError
from moneta_ingest.synthetic_books import _sample, _serial, _workbook
from moneta_ingest.upload import read_upload


def test_workbook_reads_the_movements() -> None:
    """Dates, amounts, and the account hint come from the synthetic sheet."""
    statement = parse_bankinter_xls(_sample())
    assert statement.parser == "bankinter_xls"
    assert statement.account_hint == "0000 000000000"
    assert statement.period_start is not None
    assert statement.period_start.isoformat() == "2024-01-02"
    assert statement.lines[0].amount_minor == -1050
    assert statement.lines[0].description == "COMPRA LOJA TESTE"
    assert len(statement.lines) == 3


def test_exchange_cells_are_kept() -> None:
    """The original amount and the rate are read from their own columns."""
    line = parse_bankinter_xls(_sample()).lines[1]
    assert line.original_amount_minor == -500
    assert line.original_currency == "USD"
    assert line.fx_rate == Decimal("1.10")


def test_a_balance_gap_is_a_warning() -> None:
    """A row that breaks the running balance is still returned."""
    statement = parse_bankinter_xls(_sample())
    assert statement.lines[2].balance_after_minor == 8000
    assert len(statement.notes) == 1
    assert statement.notes[0].code == "balance_mismatch"
    assert statement.notes[0].row == statement.lines[2].row_no


def test_a_number_cell_is_a_date_serial() -> None:
    """A numeric date and a numeric amount are accepted."""
    serial = _serial(2024, 1, 2)
    data = _workbook([[serial, serial, "COMPRA LOJA TESTE", "", -1.5, "EUR", "", "", ""]])
    line = parse_bankinter_xls(data).lines[0]
    assert line.booking_date.isoformat() == "2024-01-02"
    assert line.amount_minor == -150


def test_registered_workbook_parses_through_the_upload() -> None:
    """An OLE2 upload uses the registered parser and still writes nothing."""
    install()
    statement = read_upload(_sample())
    assert statement.institution == "Bankinter"
    assert len(statement.lines) == 3


@given(st.binary(max_size=64))
def test_random_bytes_are_rejected(data: bytes) -> None:
    """Bytes that are not this workbook raise a parse error."""
    with pytest.raises(ParseError):
        parse_bankinter_xls(data)


@pytest.mark.parametrize("dash", ["-", " - ", "--"])
def test_a_cell_of_dashes_is_an_absent_value(dash: str) -> None:
    """A line with no foreign amount has dashes in the three exchange columns."""
    row = ["02-01-2024", "02-01-2024", "COMPRA LOJA TESTE", dash, -1.5, "EUR", 8.5, dash, dash]
    line = parse_bankinter_xls(_workbook([row])).lines[0]
    assert (line.original_amount_minor, line.original_currency, line.fx_rate) == (None, None, None)
    assert line.balance_after_minor == 850
