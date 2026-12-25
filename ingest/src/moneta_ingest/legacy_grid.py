"""Load a workbook into plain rows. xlsx is the tested format; xlsb is the same grid."""

import zipfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from io import BytesIO
from typing import Protocol

import openpyxl
import pyxlsb

from moneta_ingest.errors import ParseError
from moneta_ingest.sniff import entry_names

_MAX_BYTES = 80 * 1024 * 1024
_MAX_ROWS = 100_000
_MAX_COLS = 128
_ZIP_MEMBERS = 2_000
_ZIP_UNCOMPRESSED = 200 * 1024 * 1024
_OPEN_ERRORS = (zipfile.BadZipFile, OSError, ValueError, KeyError, IndexError)


class _Cell(Protocol):
    """The value field of one binary cell."""

    v: object


@dataclass(frozen=True)
class Grid:
    """One sheet of raw cell values."""

    name: str
    rows: tuple[tuple[object, ...], ...]


def load_grids(data: bytes) -> tuple[Grid, ...]:
    """Read every sheet. Nothing is written to the ledger.

    Returns:
        The sheets, in workbook order.

    Raises:
        ParseError: The bytes are too large or are not a workbook.
    """
    if len(data) > _MAX_BYTES:
        raise ParseError("too_large")
    kind = _kind(data)
    if kind == "xlsx":
        return _xlsx(data)
    return _xlsb(data)


def _kind(data: bytes) -> str:
    """Tell an xlsx workbook from a binary one.

    Returns:
        `xlsx` or `xlsb`.

    Raises:
        ParseError: The zip is not a workbook.
    """
    names = _names(data)
    if "xl/workbook.xml" in names:
        return "xlsx"
    if "xl/workbook.bin" in names:
        return "xlsb"
    raise ParseError("layout_unrecognized")


def _names(data: bytes) -> set[str]:
    """List zip entries inside the legacy size budget.

    Returns:
        The entry names.
    """
    return entry_names(data, max_members=_ZIP_MEMBERS, max_uncompressed=_ZIP_UNCOMPRESSED)


def _xlsx(data: bytes) -> tuple[Grid, ...]:
    """Read an xlsx workbook.

    Returns:
        One grid per sheet.

    Raises:
        ParseError: The workbook cannot be opened.
    """
    try:
        book = openpyxl.load_workbook(BytesIO(data), read_only=True, data_only=True)
    except _OPEN_ERRORS:
        raise ParseError("layout_unrecognized") from None
    try:
        return tuple(
            _sheet(sheet.title, sheet.iter_rows(values_only=True)) for sheet in book.worksheets
        )
    finally:
        book.close()


def _xlsb(data: bytes) -> tuple[Grid, ...]:
    """Read a binary workbook.

    Returns:
        One grid per sheet.

    Raises:
        ParseError: The workbook cannot be opened.
    """
    try:
        book = pyxlsb.open_workbook(BytesIO(data))
    except _OPEN_ERRORS:
        raise ParseError("layout_unrecognized") from None
    try:
        return _xlsb_grids(book)
    finally:
        book.close()


def _xlsb_grids(book: pyxlsb.Workbook) -> tuple[Grid, ...]:
    """Copy binary sheets into grids.

    Returns:
        One grid per sheet.

    Raises:
        ParseError: A sheet cannot be read or is too tall.
    """
    grids: list[Grid] = []
    try:
        for name in book.sheets:
            sheet = book.get_sheet(name)
            try:
                grids.append(_sheet(name, _values(sheet.rows())))
            finally:
                sheet.close()
    except _OPEN_ERRORS:
        raise ParseError("layout_unrecognized") from None
    return tuple(grids)


def _values(rows: Iterator[Sequence[_Cell]]) -> Iterator[tuple[object, ...]]:
    """Copy cell values out of binary rows.

    Yields:
        Rows of plain values.
    """
    for row in rows:
        yield tuple(cell.v for cell in row[:_MAX_COLS])


def _sheet(name: str, rows: Iterator[tuple[object, ...]]) -> Grid:
    """Copy a sheet, stopping if it is taller than the cap.

    Returns:
        The grid.

    Raises:
        ParseError: The sheet has too many rows.
    """
    copied: list[tuple[object, ...]] = []
    for index, row in enumerate(rows):
        if index >= _MAX_ROWS:
            raise ParseError("too_large")
        copied.append(tuple(row[:_MAX_COLS]))
    return Grid(name, tuple(copied))
