"""Synthetic workbooks for the cached-month comparison.

The bank rows are the joint house and health amounts. The grid sheet stores
the cached month in major units, which the report reads back as minor units.
"""

from datetime import date
from io import BytesIO
from typing import Protocol

import openpyxl
from openpyxl import Workbook

from moneta_ingest.legacy_workbook import conta_titles
from moneta_ingest.synthetic_legacy import render

_HEADERS = ("Ano-Mês", "Casa", "Saúde", "Total", "Notas")


class _Sheet(Protocol):
    """The cell writer the fixture uses."""

    def cell(self, row: int, column: int, value: object = ...) -> object:
        """Write one cell."""


def workbook(cached: tuple[object, ...], *, bad: bool = False) -> bytes:
    """Build a workbook with two bank rows and one month grid.

    Args:
        cached: The cached month row, in major units.
        bad: When true, extra sheets hold labels that are not months.

    Returns:
        The xlsx bytes.
    """
    raw = render((("Conta", conta_titles(), (_house(), _health())),))
    book = openpyxl.load_workbook(BytesIO(raw))
    _grid(book, cached, bad=bad)
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _house() -> tuple[object, ...]:
    """Return the joint house row of ten euro.

    Returns:
        One bank row.
    """
    return (
        "02-01-2024",
        "02-01-2024",
        "COMPRA LOJA TESTE",
        -10,
        "Conjunta",
        "Despesas Casa",
        None,
    )


def _health() -> tuple[object, ...]:
    """Return the joint health row of two euro.

    Returns:
        One bank row.
    """
    return (
        "03-01-2024",
        "03-01-2024",
        "COMPRA LOJA CASA",
        -2,
        "Conjunta",
        "Despesas Saúde",
        None,
    )


def _grid(book: Workbook, cached: tuple[object, ...], *, bad: bool) -> None:
    """Add the month grid, and sheets whose labels are not months.

    Args:
        book: The workbook being built.
        cached: The cached month row.
        bad: When true, extra sheets hold labels that are not months.
    """
    sheet = book.create_sheet("Grelha")
    _row(sheet, 1, ("SYNTHETIC-FIXTURE",))
    _row(sheet, 2, _HEADERS)
    _row(sheet, 3, cached)
    _row(sheet, 4, (None, None))
    _row(sheet, 5, ("2024-06", 99, 99, 99, "later"))
    if bad:
        _rejected(book)


def _rejected(book: Workbook) -> None:
    """Add labels that must not be read as months.

    Args:
        book: The workbook being built.
    """
    for name, value in (("texto", "xxxx-01"), ("ano", "1999-01"), ("mes", "2024-13")):
        sheet = book.create_sheet(name)
        _row(sheet, 1, ("Ano-Mês", "Casa"))
        _row(sheet, 2, (value, 1))
    lonely = book.create_sheet("so-mes")
    _row(lonely, 1, ("Ano-Mês",))
    _row(lonely, 2, (date(2024, 1, 1),))


def _row(sheet: _Sheet, number: int, values: tuple[object, ...]) -> None:
    """Write one fixture row.

    Args:
        sheet: The sheet being written.
        number: The 1-based row.
        values: The cell values.
    """
    for column, value in enumerate(values, start=1):
        sheet.cell(number, column, value)
