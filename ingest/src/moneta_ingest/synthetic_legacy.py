"""Synthetic legacy workbooks built in memory. No workbook file is stored."""

from collections.abc import Sequence
from datetime import datetime
from io import BytesIO
from typing import Protocol

from openpyxl import Workbook

from moneta_ingest.legacy_workbook import (
    adjustment_titles,
    ajuda_titles,
    cartao_titles,
    cashback_titles,
    conta_titles,
    levantamento_titles,
)


class _Sheet(Protocol):
    """The cell writer the fixture uses."""

    title: str

    def cell(self, row: int, column: int, value: object = ...) -> object:
        """Write one cell."""


def sample_workbook() -> bytes:
    """Return a workbook with one synthetic row in each table.

    Returns:
        The xlsx bytes.
    """
    return render((
        ("Conta", conta_titles(), _conta_rows()),
        ("Levantamento", levantamento_titles(), _cash_rows()),
        ("Cartao", cartao_titles(), (_card(),)),
        ("Cashback", cashback_titles(), _cashback_rows()),
        ("Ajuste", adjustment_titles(), _adjustment_rows()),
        ("Ajuda", ajuda_titles(), _ajuda_rows()),
    ))


def shifted_conta() -> bytes:
    """Return the bank table one column to the right of column A.

    Returns:
        The xlsx bytes.
    """
    row = _bank("02-01-2024", "02-01-2024", "COMPRA LOJA TESTE", -10.5, "Conjunta")
    return render((("Conta", conta_titles(), (row,)),), start_column=2)


def scope_edges() -> bytes:
    """Return a scope sheet with a long label, a bad date, and a trailing blank.

    Returns:
        The xlsx bytes.
    """
    long_label = "A" * 501
    rows = (
        (long_label, "01-01-2024"),
        ("Conjunta", "01-01-1999"),
        ("Conjunta", "01-01-2024"),
        ("Isolada - A", "02-01-2024"),
        (None, None),
        ("Depois", "03-01-2024"),
    )
    return render((("Ajuda", ajuda_titles(), rows),))


def prose_workbook() -> bytes:
    """Return a workbook whose cells are not a legacy table.

    Returns:
        The xlsx bytes.
    """
    return render((("Notas", ("Hello",), (("page",),)),))


def render(
    sheets: Sequence[tuple[str, tuple[str, ...], tuple[tuple[object, ...], ...]]],
    *,
    start_column: int = 1,
) -> bytes:
    """Draw sheets. The first cell marks the file as a fixture.

    Returns:
        The xlsx bytes.
    """
    book = Workbook()
    first = True
    for title, headers, rows in sheets:
        sheet = book.active if first else book.create_sheet(title)
        first = False
        sheet.title = title
        _write(sheet, 1, 1, ("SYNTHETIC-FIXTURE",))
        _write(sheet, 2, start_column, headers)
        for offset, row in enumerate(rows):
            _write(sheet, 3 + offset, start_column, row)
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _conta_rows() -> tuple[tuple[object, ...], ...]:
    """Return the bank rows, including two skipped cells and a row after the blank.

    Returns:
        The rows.
    """
    return (
        _bank("02-01-2024", "02-01-2024", "COMPRA LOJA TESTE", -10.5, "Conjunta"),
        _bank(
            datetime(2024, 1, 3),
            45293,
            "COMPRA OUTRA LOJA",
            "-1,00",
            "Isolada - A",
        ),
        _bank("01-01-1999", "01-01-2024", "COMPRA LOJA TESTE", -1, "Conjunta"),
        _bank("04-01-2024", "04-01-2024", "COMPRA LOJA TESTE", "nope", "Conjunta"),
        (None, None, None, None, None, None, None),
        _bank("05-01-2024", "05-01-2024", "COMPRA DEPOIS", -1, "Conjunta"),
    )


def _cash_rows() -> tuple[tuple[object, ...], ...]:
    """Return the cash row.

    Returns:
        The rows.
    """
    return (("05-01-2024", "COMPRA LOJA TESTE", 10, "Despesas Casa"),)


def _cashback_rows() -> tuple[tuple[object, ...], ...]:
    """Return the cashback row.

    Returns:
        The rows.
    """
    return (("08-01-2024", "COMPRA LOJA TESTE", -10.5, 0.32, "Cetelem"),)


def _adjustment_rows() -> tuple[tuple[object, ...], ...]:
    """Return the adjustment row.

    Returns:
        The rows.
    """
    return (("Ajuste teste", 5, "09-01-2024"),)


def _ajuda_rows() -> tuple[tuple[object, ...], ...]:
    """Return the scope rows.

    Returns:
        The rows.
    """
    return (("Conjunta", "01-01-2024"), ("Isolada - A", None))


def _bank(
    booking: object,
    value: object,
    description: str,
    amount: object,
    scope: str,
) -> tuple[object, ...]:
    """Build one bank row. A joint row keeps a detail; the other does not.

    Returns:
        The cells.
    """
    detail = "Loja" if scope == "Conjunta" else None
    return (booking, value, description, amount, scope, "Despesas Casa", detail)


def _card() -> tuple[object, ...]:
    """Build one closed-card row.

    Returns:
        The cells.
    """
    return ("06-01-2024", "COMPRA LOJA TESTE", "1.234,50", "Despesas Casa", "07-01-2024")


def _write(sheet: _Sheet, row: int, start: int, values: Sequence[object]) -> None:
    """Write one row starting at `start`."""
    for offset, value in enumerate(values):
        sheet.cell(row=row, column=start + offset, value=value)
