"""In-memory workbooks for parser tests. No statement file is read."""

import io
from typing import BinaryIO, Protocol, runtime_checkable

from moneta_ingest.bankinter_xls import column_titles
from moneta_ingest.workbook_io import date_serial, new_workbook


@runtime_checkable
class _Writable(Protocol):
    """A sheet that accepts cell values."""

    def write(self, row: int, col: int, value: object) -> None:
        """Write one cell."""
        ...


@runtime_checkable
class _Workbook(Protocol):
    """A workbook that can add a sheet and save bytes."""

    def add_sheet(self, name: str) -> object:
        """Add one sheet."""
        ...

    def save(self, target: BinaryIO) -> None:
        """Write the OLE2 bytes."""
        ...


def _open() -> _Workbook:
    """Open a new workbook.

    Returns:
        The workbook.

    Raises:
        RuntimeError: The writer did not return a workbook.
    """
    opened: object = new_workbook()
    if not isinstance(opened, _Workbook):
        raise RuntimeError("workbook")
    return opened


def _sheet(book: _Workbook) -> _Writable:
    """Add the movement sheet.

    Returns:
        The sheet.

    Raises:
        RuntimeError: The writer did not return a sheet.
    """
    added: object = book.add_sheet("Movimentos")
    if not isinstance(added, _Writable):
        raise RuntimeError("sheet")
    return added


def _workbook(rows: list[list[object]], *, marker: str = "Bankinter") -> bytes:
    """Build an OLE2 workbook in memory.

    Returns:
        The workbook bytes.
    """
    book = _open()
    sheet = _sheet(book)
    sheet.write(0, 0, "SYNTHETIC-FIXTURE")
    sheet.write(1, 0, marker)
    sheet.write(2, 0, "99-99-2024 a 01-01-2024")
    sheet.write(3, 0, "02-01-2024 a 31-01-2024")
    sheet.write(4, 0, "Conta à Ordem: 0000 000000000")
    for column, title in enumerate(column_titles()):
        sheet.write(5, column, title)
    for offset, row in enumerate(rows):
        for column, value in enumerate(row):
            sheet.write(6 + offset, column, value)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _one(
    amount: object,
    *,
    description: object = "COMPRA LOJA TESTE",
    currency: str = "EUR",
    original: str = "-",
    booking: str = "02-01-2024",
) -> bytes:
    """Build a workbook with one movement.

    Returns:
        The workbook bytes.
    """
    row = [booking, "02-01-2024", description, original, amount, currency, "", "-", "-"]
    return _workbook([row])


def _serial(year: int, month: int, day: int) -> float:
    """Return an Excel date serial for one calendar day.

    Returns:
        The serial.
    """
    return date_serial(year, month, day)


def _untitled() -> bytes:
    """Build a workbook that has the marker and no column titles.

    Returns:
        The workbook bytes.
    """
    book = _open()
    sheet = _sheet(book)
    sheet.write(1, 0, "Bankinter")
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _sample() -> bytes:
    """Three synthetic movements, the last with a balance that does not continue.

    Returns:
        The workbook bytes.
    """
    return _workbook([
        ["02-01-2024", "02-01-2024", "COMPRA LOJA TESTE", "-", "-10,50", "EUR", "89,50", "-", "-"],
        [
            "03-01-2024",
            "03-01-2024",
            "COMPRA OUTRA LOJA",
            "-5,00USD",
            "-5,00",
            "EUR",
            "84,50",
            "1,10 (USD/EUR)",
            "03-01-2024",
        ],
        ["04-01-2024", "04-01-2024", "COMPRA LOJA TESTE", "-", "-1,00", "EUR", "80,00", "-", "-"],
        ["", "", "IGNORE", "", "", "", "", "", ""],
        ["05-01-2024", "05-01-2024", "COMPRA DEPOIS", "-", "-1,00", "EUR", "79,00", "-", "-"],
    ])
