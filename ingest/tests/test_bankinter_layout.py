"""More rejected checking-account cells. No personal file is read."""

import pytest

from moneta_ingest.bankinter_xls import parse_bankinter_xls
from moneta_ingest.errors import ParseError
from moneta_ingest.synthetic_books import _one, _workbook


def test_an_unreadable_book_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """A workbook object without a date mode is not this layout."""

    class Book:
        """A stand-in with no date mode."""

        datemode = None

        def sheets(self) -> list[object]:
            """Return no sheets."""
            return []

    monkeypatch.setattr("moneta_ingest.workbook_io.xlrd.open_workbook", lambda **_kwargs: Book())
    with pytest.raises(ParseError) as caught:
        parse_bankinter_xls(b"not-a-workbook")
    assert caught.value.code == "layout_unrecognized"


def test_a_bad_period_is_ignored() -> None:
    """A period that is not two dates leaves the real period in place."""
    statement = parse_bankinter_xls(_workbook([]))
    assert statement.period_start is not None
    assert statement.period_end is not None


def test_empty_text_cells_are_rejected() -> None:
    """A movement needs a description and an amount."""
    with pytest.raises(ParseError) as text_error:
        parse_bankinter_xls(_one("-1,00", description=""))
    assert text_error.value.column == "description"
    with pytest.raises(ParseError) as amount_error:
        parse_bankinter_xls(_one(""))
    assert amount_error.value.code == "bad_amount"
    with pytest.raises(ParseError) as numeric_error:
        parse_bankinter_xls(_one("-1,00", description=12))
    assert numeric_error.value.column == "description"


def test_amount_currency_and_original_cells() -> None:
    """Blank text, a bad currency, an early year, and a bad original are rejected."""
    with pytest.raises(ParseError) as spaced_error:
        parse_bankinter_xls(_one(" "))
    assert spaced_error.value.column == "amount"
    with pytest.raises(ParseError) as foreign_error:
        parse_bankinter_xls(_one("-1,00", currency="euro"))
    assert foreign_error.value.column == "currency"
    with pytest.raises(ParseError) as early_error:
        parse_bankinter_xls(_one("-1,00", booking="01-01-1999"))
    assert early_error.value.column == "booking_date"
    with pytest.raises(ParseError) as original_error:
        parse_bankinter_xls(_one("-1,00", original="nope"))
    assert original_error.value.column == "original_amount"


def _not_a_workbook() -> object:
    """Return a value that is not a workbook."""
    return object()


def test_a_writer_must_return_a_workbook(monkeypatch: pytest.MonkeyPatch) -> None:
    """A writer that is not a workbook cannot build the fixture."""
    monkeypatch.setattr("moneta_ingest.synthetic_books.new_workbook", _not_a_workbook)
    with pytest.raises(RuntimeError):
        _workbook([])


def test_a_writer_must_return_a_sheet(monkeypatch: pytest.MonkeyPatch) -> None:
    """A workbook that adds no sheet cannot build the fixture."""

    class Book:
        """A stand-in that adds a value that is not a sheet."""

        def add_sheet(self, name: str) -> object:
            """Return a value that cannot store cells."""
            _ = name
            return object()

        def save(self, target: object) -> None:
            """Ignore the destination."""
            _ = target

    monkeypatch.setattr("moneta_ingest.synthetic_books.new_workbook", Book)
    with pytest.raises(RuntimeError):
        _workbook([])
