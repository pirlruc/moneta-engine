"""Synthetic legacy workbooks built in memory. No workbook file is stored.

The sheets have the layout of the household workbook, with invented names and figures.
"""

from collections.abc import Sequence
from datetime import datetime
from io import BytesIO
from typing import Protocol, TypedDict, Unpack

from openpyxl import Workbook

from moneta_ingest.legacy_layout import (
    CARTAO,
    CASHBACK_SHEET,
    CONTA,
    JOINT_SHEET,
    LEVANTAMENTO,
    REFERENCE_LABEL,
    SCOPE_SHEET,
    SCOPE_TITLES,
)

Row = tuple[object, ...]
Sheet = tuple[str, Row, tuple[Row, ...]]


class _Sheet(Protocol):
    """The cell writer the fixture uses."""

    title: str

    def cell(self, row: int, column: int, value: object = ...) -> object:
        """Write one cell."""


def conta_titles() -> tuple[str, ...]:
    """Return the bank-ledger header row.

    Returns:
        The labels, in order.
    """
    return CONTA.titles


def bank_sheet(rows: Sequence[Row]) -> Sheet:
    """Return the bank sheet. Short rows are padded to the header.

    Returns:
        The sheet name, header row, and rows.
    """
    return CONTA.sheets[0], CONTA.titles, tuple(rows)


def cash_sheet(rows: Sequence[Row]) -> Sheet:
    """Return the withdrawal sheet.

    Returns:
        The sheet name, header row, and rows.
    """
    return LEVANTAMENTO.sheets[0], LEVANTAMENTO.titles, tuple(rows)


def card_sheet(rows: Sequence[Row]) -> Sheet:
    """Return the closed-card sheet.

    Returns:
        The sheet name, header row, and rows.
    """
    return CARTAO.sheets[0], CARTAO.titles, tuple(rows)


def cashback_sheet(
    cetelem: Sequence[Row] = (),
    curve: Sequence[Row] = (),
    plutus: Sequence[Row] = (),
) -> Sheet:
    """Return the sheet with four programme blocks side by side.

    A row is date, description, amount, cashback. A purchase is negative. Curve marks the
    rows that are cashback. Plutus has a token count before a rate, and then a price.

    Returns:
        The sheet name, the programme names, and the header row with the rows.
    """
    names = _spread({0: ("Cetelem",), 6: ("Curve",), 11: ("Plutus",), 20: ("Pluton",)})
    titles = _spread({
        0: ("Data", "Descritivo", "Valor", "Cashback", "Ano-Mês"),
        6: ("Data", "Descritivo", "Valor", "Cashback"),
        11: ("Data", "Descritivo", "Valor outra nota", "Valor", "Cashback", "A", "B", "C"),
        20: ("Resumo", "Total"),
    })
    body: list[Row] = [titles]
    for index in range(max(len(cetelem), len(curve), len(plutus))):
        blocks: dict[int, Row] = {}
        for start, rows in ((0, cetelem), (6, curve), (11, plutus)):
            if index < len(rows):
                blocks[start] = tuple(rows[index])
        if index == 0:
            blocks[20] = ("Acumulado", 1)
        body.append(_spread(blocks))
    return CASHBACK_SHEET, names, tuple(body)


def joint_sheet(reference: object = 3000) -> Sheet:
    """Return the settlement sheet with the reference income beside its label.

    Returns:
        The sheet name, a title row, and the labelled cell.
    """
    return JOINT_SHEET, ("Fixture",), (_spread({21: (REFERENCE_LABEL, reference)}),)


def scope_sheet(rows: Sequence[Row]) -> Sheet:
    """Return the scope list.

    Returns:
        The sheet name, header row, and rows.
    """
    return SCOPE_SHEET, SCOPE_TITLES, tuple(rows)


class BankCells(TypedDict, total=False):
    """The bank cells a fixture seldom changes."""

    value: object
    description: object
    category: str
    detail: str | None


class CashCells(TypedDict, total=False):
    """The withdrawal cells a fixture seldom changes."""

    booking: object
    scope: str
    category: str | None
    detail: str | None


class CardCells(TypedDict, total=False):
    """The card cells a fixture seldom changes."""

    description: str
    category: str | None
    value: object


def bank_row(
    booking: object = "02-01-2024",
    amount: object = -10.5,
    scope: str = "Conjunta",
    **other: Unpack[BankCells],
) -> Row:
    """Build one bank row. The value date is the booking date unless given.

    Returns:
        The cells.
    """
    second = other.get("value")
    return (
        booking,
        booking if second is None else second,
        other.get("description", "COMPRA LOJA TESTE"),
        amount,
        scope,
        other.get("category", "Despesas Casa"),
        other.get("detail"),
        2024,
        "2024-01",
    )


def cash_row(
    description: object = "COMPRA LOJA TESTE",
    amount: object = 10,
    **other: Unpack[CashCells],
) -> Row:
    """Build one withdrawal row.

    Returns:
        The cells.
    """
    return (
        other.get("booking", "05-01-2024"),
        description,
        amount,
        other.get("scope", "Conjunta"),
        other.get("category", "Despesas Casa"),
        other.get("detail"),
        2024,
        "2024-01",
    )


def card_row(
    amount: object = "9.999,99",
    settled: object = "07-01-2024",
    **other: Unpack[CardCells],
) -> Row:
    """Build one closed-card row.

    Returns:
        The cells.
    """
    description = other.get("description", "COMPRA LOJA TESTE")
    category = other.get("category", "Despesas Casa")
    value = other.get("value", "06-01-2024")
    head = ("06-01-2024", value, 1, description, amount, "Conjunta", category)
    return (*head, None, 2024, "2024-01", settled)


def sample_workbook() -> bytes:
    """Return a workbook with one synthetic row in each table.

    Returns:
        The xlsx bytes.
    """
    return render((
        bank_sheet(_conta_rows()),
        cash_sheet((cash_row(),)),
        card_sheet((card_row(),)),
        cashback_sheet(
            (("08-01-2024", "COMPRA LOJA TESTE", -10.5, 0.32),),
            (("08-01-2024", "COMPRA LOJA CASA", 0.04, "X"),),
            (("08-01-2024", "COMPRA LOJA CASA", -8, 0.0533, 0.03, 4.5),),
        ),
        joint_sheet(),
        scope_sheet((("Conjunta", "01-01-2024"), ("Isolada - A", None))),
    ))


def shifted_conta() -> bytes:
    """Return the bank table one column to the right of column A.

    Returns:
        The xlsx bytes.
    """
    return render((bank_sheet((bank_row(),)),), start_column=2)


def scope_edges() -> bytes:
    """Return a scope sheet with a long label, a bad date, and a trailing blank.

    Returns:
        The xlsx bytes.
    """
    rows = (
        ("A" * 501, "01-01-2024"),
        ("Conjunta", "01-01-1999"),
        ("Conjunta", "01-01-2024"),
        ("Isolada - A", "02-01-2024"),
        (None, None),
        ("Depois", "03-01-2024"),
    )
    return render((scope_sheet(rows),))


def prose_workbook() -> bytes:
    """Return a workbook whose cells are not a legacy table.

    Returns:
        The xlsx bytes.
    """
    return render((("Notas", ("Hello",), (("page",),)),))


def render(sheets: Sequence[Sheet], *, start_column: int = 1) -> bytes:
    """Draw sheets with the header on the first row. A first sheet marks the fixture.

    Returns:
        The xlsx bytes.
    """
    book = Workbook()
    marker = book.active
    marker.title = "Fixture"
    _write(marker, 1, 1, ("SYNTHETIC-FIXTURE",))
    for title, headers, rows in sheets:
        sheet = book.create_sheet(title)
        _write(sheet, 1, start_column, headers)
        for offset, row in enumerate(rows):
            _write(sheet, 2 + offset, start_column, row)
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _conta_rows() -> tuple[Row, ...]:
    """Return the bank rows, including two skipped rows and a blank one.

    Returns:
        The rows.
    """
    return (
        bank_row(detail="Loja"),
        bank_row(
            datetime(2024, 1, 3),
            "-1,00",
            "Isolada - A",
            value=45293,
            description="COMPRA OUTRA LOJA",
        ),
        bank_row("01-01-1999", -1, value="01-01-2024"),
        bank_row("04-01-2024", "nope"),
        (None,) * 9,
        bank_row("05-01-2024", -1, description="COMPRA DEPOIS"),
    )


def _spread(blocks: dict[int, Row]) -> Row:
    """Place cells at their columns.

    Returns:
        One row, blank between the blocks.
    """
    cells: list[object] = []
    for start in sorted(blocks):
        cells.extend([None] * (start - len(cells)))
        cells.extend(blocks[start])
    return tuple(cells)


def _write(sheet: _Sheet, row: int, start: int, values: Sequence[object]) -> None:
    """Write one row starting at `start`."""
    for offset, value in enumerate(values):
        sheet.cell(row=row, column=start + offset, value=value)
