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
from moneta_ingest.legacy_workbook import conta_titles, read
from moneta_ingest.synthetic_legacy import prose_workbook, sample_workbook, shifted_conta


def test_bad_cells_become_anomalies_without_their_text() -> None:
    """A year outside the range and a bad amount are skipped."""
    anomalies = read(sample_workbook()).anomalies
    assert [item.code for item in anomalies] == ["bad_date", "bad_amount"]
    assert all(item.table == "conta" for item in anomalies)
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
        )
        return [[_Value(value) for value in header], [_Value(value) for value in purchase]]

    def close(self) -> None:
        """Release nothing."""


@dataclass
class _Value:
    """One binary cell value."""

    v: object
