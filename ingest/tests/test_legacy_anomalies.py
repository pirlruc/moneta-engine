"""Closed failures for a synthetic legacy workbook."""

import contextlib
import zipfile
from dataclasses import dataclass
from datetime import date
from io import BytesIO

import pytest
from hypothesis import given
from hypothesis import strategies as st

from moneta_ingest.errors import ParseError
from moneta_ingest.legacy_workbook import read
from moneta_ingest.synthetic_legacy import (
    conta_titles,
    prose_workbook,
    sample_workbook,
    shifted_conta,
)


def test_bad_cells_become_anomalies_without_their_text() -> None:
    """A year outside the range and a bad amount are skipped."""
    anomalies = read(sample_workbook()).anomalies
    found = [(item.code, item.column) for item in anomalies if item.table == "tbConta"]
    assert found == [("bad_date", "Data Movimento"), ("bad_amount", "Montante")]
    assert "1999" not in str(anomalies)
    assert "nope" not in str(anomalies)


def test_a_shifted_header_is_found() -> None:
    """The header is found by its labels, so it need not start in column A."""
    row = read(shifted_conta()).conta[0]
    assert row.booking_date == date(2024, 1, 2)
    assert row.amount_minor == -1050


def test_a_workbook_without_a_table_is_rejected() -> None:
    """Prose and an empty zip fail closed."""
    with pytest.raises(ParseError) as caught:
        read(prose_workbook())
    assert caught.value.code == "layout_unrecognized"


def test_a_broken_binary_workbook_is_rejected() -> None:
    """A zip that claims to be a binary workbook but is not one fails closed."""
    assert _read(_zip("xl/workbook.bin", b"")).code == "layout_unrecognized"


def test_a_broken_xlsx_is_rejected() -> None:
    """A zip that claims to be xlsx but is not a workbook fails closed."""
    assert _read(_zip("xl/workbook.xml", b"<x")).code == "layout_unrecognized"


def test_an_oversized_workbook_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """A workbook over the byte cap fails closed."""
    monkeypatch.setattr("moneta_ingest.legacy_grid._MAX_BYTES", 1)
    assert _read(sample_workbook()).code == "too_large"


def test_a_sheet_over_the_row_cap_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """A sheet over the row cap fails closed."""
    monkeypatch.setattr("moneta_ingest.legacy_grid._MAX_ROWS", 2)
    assert _read(sample_workbook()).code == "too_large"


def test_a_zip_without_a_workbook_is_rejected() -> None:
    """A zip that is neither xlsx nor xlsb fails closed."""
    assert _read(_zip("xl/other.xml", b"<x")).code == "layout_unrecognized"


def test_a_binary_sheet_error_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    """A binary sheet that cannot be opened fails closed."""

    def _open(_name: object) -> _Broken:
        """Return a book whose only sheet is missing.

        Returns:
            The book.
        """
        return _Broken()

    monkeypatch.setattr("moneta_ingest.legacy_grid.pyxlsb.open_workbook", _open)
    assert _read(_zip("xl/workbook.bin", b"")).code == "layout_unrecognized"


def test_the_error_helper_rejects_a_valid_workbook() -> None:
    """The helper raises when parsing succeeds."""
    with pytest.raises(AssertionError):
        _read(sample_workbook())


def test_an_unknown_binary_sheet_is_absent() -> None:
    """The stand-in book only opens the bank sheet."""
    with pytest.raises(KeyError):
        _Book().get_sheet("Outro")


def test_binary_rows_use_the_same_tables(monkeypatch: pytest.MonkeyPatch) -> None:
    """A binary workbook is read through the same header search."""

    def _open(_name: object) -> _Book:
        """Return a book with one bank row.

        Returns:
            The book.
        """
        return _Book()

    monkeypatch.setattr("moneta_ingest.legacy_grid.pyxlsb.open_workbook", _open)
    book = read(_zip("xl/workbook.bin", b""))
    assert book.conta[0].description == "COMPRA LOJA TESTE"
    assert book.conta[0].amount_minor == -1050


@given(st.binary(max_size=32))
def test_random_zip_bytes_raise_parse_error(payload: bytes) -> None:
    """Bytes that claim to be a zip either parse or raise a parse code."""
    with contextlib.suppress(ParseError):
        read(b"PK\x03\x04" + payload)


def _read(data: bytes) -> ParseError:
    """Return the parse error.

    Returns:
        The error.

    Raises:
        AssertionError: Parsing succeeded.
    """
    try:
        read(data)
    except ParseError as exc:
        return exc
    raise AssertionError("parsed")


def _zip(name: str, payload: bytes) -> bytes:
    """Build a tiny zip.

    Returns:
        The zip bytes.
    """
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, payload)
    return buffer.getvalue()


class _Broken:
    """A binary workbook whose sheet cannot be opened."""

    sheets = ["Nope"]

    def get_sheet(self, idx: str) -> object:
        """Refuse every sheet.

        Raises:
            KeyError: The sheet is not available.
        """
        raise KeyError(idx)

    def close(self) -> None:
        """Release nothing."""


class _Book:
    """A stand-in binary workbook."""

    sheets = ["Conta"]

    def get_sheet(self, idx: str) -> "_Sheet":
        """Open the only sheet.

        Returns:
            The sheet.
        """
        if idx != "Conta":
            raise KeyError(idx)
        return _Sheet()

    def close(self) -> None:
        """Release nothing."""


class _Sheet:
    """One synthetic bank sheet."""

    def rows(self) -> list[list["_Value"]]:
        """Return the header and one purchase.

        Returns:
            The rows.
        """
        header = conta_titles()
        purchase = (
            "02-01-2024",
            "02-01-2024",
            "COMPRA LOJA TESTE",
            -10.5,
            "Conjunta",
            "Despesas Casa",
            "Loja",
            2024,
        )
        return [[_Value(value) for value in header], [_Value(value) for value in purchase]]

    def close(self) -> None:
        """Release nothing."""


@dataclass
class _Value:
    """One binary cell value."""

    v: object
