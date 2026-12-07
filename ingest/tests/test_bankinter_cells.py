"""Rejected checking-account workbooks. No personal file is read."""

import pytest

from moneta_ingest.bankinter_xls import parse_bankinter_xls
from moneta_ingest.errors import ParseError
from moneta_ingest.synthetic_books import _one, _serial, _untitled, _workbook


def test_a_serial_that_is_not_a_date_is_rejected() -> None:
    """A numeric date the library rejects is a bad date."""
    data = _workbook([[-1, -1, "COMPRA LOJA TESTE", "", "-1,00", "EUR", "", "", ""]])
    with pytest.raises(ParseError) as caught:
        parse_bankinter_xls(data)
    assert caught.value.column == "booking_date"


def test_a_date_outside_the_range_is_rejected() -> None:
    """A serial before the accepted years is a bad date."""
    serial = _serial(1999, 1, 2)
    data = _workbook([[serial, serial, "COMPRA LOJA TESTE", "", "-1,00", "EUR", "", "", ""]])
    with pytest.raises(ParseError) as caught:
        parse_bankinter_xls(data)
    assert caught.value.column == "booking_date"


def _not_a_day(*_args: object) -> object:
    """Return a value that is not a calendar day."""
    return object()


def test_a_date_cell_must_convert(monkeypatch: pytest.MonkeyPatch) -> None:
    """A numeric date that does not become a day is rejected."""
    monkeypatch.setattr("moneta_ingest.workbook_io.xlrd.xldate_as_datetime", _not_a_day)
    data = _workbook([[1, 1, "COMPRA LOJA TESTE", "", "-1,00", "EUR", "", "", ""]])
    with pytest.raises(ParseError) as caught:
        parse_bankinter_xls(data)
    assert caught.value.code == "bad_date"


def test_sheets_must_be_a_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """A workbook whose sheet list is not a list is rejected."""

    class Book:
        """A stand-in that returns the wrong sheet container."""

        datemode = 0

        def sheets(self) -> str:
            """Return a value that is not a sheet list."""
            return "nope"

    monkeypatch.setattr("moneta_ingest.workbook_io.xlrd.open_workbook", lambda **_kwargs: Book())
    with pytest.raises(ParseError) as caught:
        parse_bankinter_xls(b"not-a-workbook")
    assert caught.value.code == "layout_unrecognized"


def test_bad_cells_name_the_column() -> None:
    """A bad date and a bad amount name the column and not the cell text."""
    dated = _one("-1,00", booking="32-01-2024")
    with pytest.raises(ParseError) as caught:
        parse_bankinter_xls(dated)
    assert caught.value.code == "bad_date"
    assert caught.value.column == "booking_date"
    priced = _one("nope")
    with pytest.raises(ParseError) as priced_error:
        parse_bankinter_xls(priced)
    assert priced_error.value.code == "bad_amount"
    assert "nope" not in str(priced_error.value)


def test_the_marker_and_the_titles_are_required() -> None:
    """Another title cell, or a sheet without the titles, is not this layout."""
    with pytest.raises(ParseError) as caught:
        parse_bankinter_xls(_workbook([], marker="Other"))
    assert caught.value.code == "layout_unrecognized"
    with pytest.raises(ParseError) as missing:
        parse_bankinter_xls(_untitled())
    assert missing.value.code == "layout_unrecognized"
