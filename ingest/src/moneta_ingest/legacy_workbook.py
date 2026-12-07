"""Legacy workbook reader. Tables are found by header text, not by coordinates."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from moneta_contracts.legacy import (
    LegacyAdjustment,
    LegacyAnomaly,
    LegacyCashbackRow,
    LegacyContaRow,
    LegacySpendRow,
    LegacyWorkbook,
)
from moneta_ingest.errors import ParseError
from moneta_ingest.folding import fold_label
from moneta_ingest.legacy_grid import Grid, load_grids
from moneta_ingest.legacy_rows import (
    adjustment_row,
    cashback_row,
    conta_row,
    read_day,
    required_text,
    spend_row,
)

_CONTA = (
    "Data Movimento",
    "Data Valor",
    "Descritivo",
    "Montante",
    "Tipo",
    "Categoria",
    "Detalhe",
)
_LEVANTAMENTO = ("Data", "Descritivo", "Montante", "Categoria")
_CARTAO = ("Data", "Descritivo", "Montante", "Categoria", "Movimento Conta")
_CASHBACK = ("Data", "Descritivo", "Montante", "Cashback", "Programa")
_ADJUSTMENT = ("Rótulo", "Montante", "Data")
_AJUDA = ("Tipo", "Data Início")

_Row = LegacyContaRow | LegacySpendRow | LegacyCashbackRow | LegacyAdjustment


def conta_titles() -> tuple[str, ...]:
    """Return the bank-ledger header labels.

    Returns:
        The labels, in order.
    """
    return _CONTA


def levantamento_titles() -> tuple[str, ...]:
    """Return the cash-and-card header labels.

    Returns:
        The labels, in order.
    """
    return _LEVANTAMENTO


def cartao_titles() -> tuple[str, ...]:
    """Return the closed-card header labels.

    Returns:
        The labels, in order.
    """
    return _CARTAO


def cashback_titles() -> tuple[str, ...]:
    """Return the cashback header labels.

    Returns:
        The labels, in order.
    """
    return _CASHBACK


def adjustment_titles() -> tuple[str, ...]:
    """Return the settlement-adjustment header labels.

    Returns:
        The labels, in order.
    """
    return _ADJUSTMENT


def ajuda_titles() -> tuple[str, ...]:
    """Return the scope-list header labels.

    Returns:
        The labels, in order.
    """
    return _AJUDA


def read(source: bytes | Path) -> LegacyWorkbook:
    """Read a legacy workbook. The ledger is not written.

    Returns:
        The recognized tables and the rows that were skipped.

    Raises:
        ParseError: The bytes are not a workbook or contain none of the tables.
    """
    grids = load_grids(_bytes(source))
    ledger = _ledger(grids)
    extras = _extras(grids)
    if not ledger.seen and not extras.seen:
        raise ParseError("layout_unrecognized")
    return LegacyWorkbook(
        conta=ledger.conta,
        levantamento=ledger.levantamento,
        cartao=ledger.cartao,
        cashback=extras.cashback,
        adjustments=extras.adjustments,
        scopes=extras.scopes,
        start_date=extras.start_date,
        anomalies=[*ledger.anomalies, *extras.anomalies],
    )


def _bytes(source: bytes | Path) -> bytes:
    """Read a path, or return bytes unchanged.

    Returns:
        The workbook bytes.
    """
    if isinstance(source, bytes):
        return source
    return Path(source).read_bytes()


@dataclass(frozen=True)
class _Ledger:
    """The three movement tables."""

    conta: list[LegacyContaRow]
    levantamento: list[LegacySpendRow]
    cartao: list[LegacySpendRow]
    anomalies: list[LegacyAnomaly]
    seen: bool


@dataclass(frozen=True)
class _Extras:
    """Cashback, adjustments, and the scope list."""

    cashback: list[LegacyCashbackRow]
    adjustments: list[LegacyAdjustment]
    scopes: list[str]
    start_date: date | None
    anomalies: list[LegacyAnomaly]
    seen: bool


def _ledger(grids: Sequence[Grid]) -> _Ledger:
    """Read the movement tables.

    Returns:
        The rows and whether any header was present.
    """
    conta, anomalies, seen = _table(grids, _CONTA, conta_row)
    levantamento, more, found = _spend(grids, _LEVANTAMENTO, "levantamento", False)
    cartao, card_notes, card_found = _spend(grids, _CARTAO, "cartao", True)
    return _Ledger(
        conta,
        levantamento,
        cartao,
        [*anomalies, *more, *card_notes],
        seen or found or card_found,
    )


def _extras(grids: Sequence[Grid]) -> _Extras:
    """Read cashback, adjustments, and scopes.

    Returns:
        The rows and whether any header was present.
    """
    cashback, cash_notes, cash_found = _table(grids, _CASHBACK, cashback_row)
    adjustments, adjust_notes, adjust_found = _table(grids, _ADJUSTMENT, adjustment_row)
    scopes, start, ajuda_notes, ajuda_found = _ajuda(grids)
    return _Extras(
        cashback,
        adjustments,
        scopes,
        start,
        [*cash_notes, *adjust_notes, *ajuda_notes],
        cash_found or adjust_found or ajuda_found,
    )


def _table[T: _Row](
    grids: Sequence[Grid],
    titles: tuple[str, ...],
    build: Callable[[tuple[object, ...], int], T | LegacyAnomaly],
) -> tuple[list[T], list[LegacyAnomaly], bool]:
    """Read one table.

    Returns:
        The rows, the anomalies, and whether the header was present.
    """
    found = _locate(grids, titles)
    if found is None:
        return [], [], False
    rows, anomalies = _body(found, len(titles), build)
    return rows, anomalies, True


def _spend(
    grids: Sequence[Grid],
    titles: tuple[str, ...],
    table: str,
    with_settlement: bool,
) -> tuple[list[LegacySpendRow], list[LegacyAnomaly], bool]:
    """Read a cash or card table.

    Returns:
        The rows, the anomalies, and whether the header was present.
    """

    def build(cells: tuple[object, ...], row: int) -> LegacySpendRow | LegacyAnomaly:
        """Build one spend row.

        Returns:
            The row, or an anomaly.
        """
        return spend_row(cells, row, table, with_settlement=with_settlement)

    return _table(grids, titles, build)


def _ajuda(
    grids: Sequence[Grid],
) -> tuple[list[str], date | None, list[LegacyAnomaly], bool]:
    """Read the scope list and the first start date.

    Returns:
        The scope labels, the start date, the anomalies, and whether the header exists.
    """
    found = _locate(grids, _AJUDA)
    if found is None:
        return [], None, [], False
    labels: list[str] = []
    start: date | None = None
    anomalies: list[LegacyAnomaly] = []
    grid, header, start_col = found
    for offset, row in enumerate(grid.rows[header + 1 :]):
        sheet_row = header + offset + 2
        cells = _slice(row, start_col, len(_AJUDA))
        if _blank(cells[0]):
            break
        parsed = _scope(cells, sheet_row)
        if isinstance(parsed, LegacyAnomaly):
            anomalies.append(parsed)
            continue
        labels.append(parsed[0])
        if start is None:
            start = parsed[1]
    return labels, start, anomalies, True


def _scope(cells: tuple[object, ...], row: int) -> tuple[str, date | None] | LegacyAnomaly:
    """Read one scope label and an optional start date.

    Returns:
        The label and date, or an anomaly.
    """
    label = required_text(cells[0], "ajuda", row)
    if isinstance(label, LegacyAnomaly):
        return label
    if cells[1] is None or (isinstance(cells[1], str) and cells[1].strip() == ""):
        return label, None
    day = read_day(cells[1], "ajuda", row)
    if isinstance(day, LegacyAnomaly):
        return day
    return label, day


def _body[T: _Row](
    found: tuple[Grid, int, int],
    width: int,
    build: Callable[[tuple[object, ...], int], T | LegacyAnomaly],
) -> tuple[list[T], list[LegacyAnomaly]]:
    """Read data rows until the first column is blank.

    Returns:
        The rows and the anomalies.
    """
    grid, header, start_col = found
    rows: list[T] = []
    anomalies: list[LegacyAnomaly] = []
    for offset, row in enumerate(grid.rows[header + 1 :]):
        cells = _slice(row, start_col, width)
        if _blank(cells[0]):
            break
        parsed = build(cells, header + offset + 2)
        if isinstance(parsed, LegacyAnomaly):
            anomalies.append(parsed)
        else:
            rows.append(parsed)
    return rows, anomalies


def _locate(grids: Sequence[Grid], titles: tuple[str, ...]) -> tuple[Grid, int, int] | None:
    """Find a header window.

    Returns:
        The sheet, the header row index, and the first column, or None.
    """
    wanted = tuple(fold_label(title) for title in titles)
    width = len(wanted)
    for grid in grids:
        for index, row in enumerate(grid.rows):
            found = _window(row, wanted, width)
            if found is not None:
                return grid, index, found
    return None


def _window(row: tuple[object, ...], wanted: tuple[str, ...], width: int) -> int | None:
    """Return the column where `wanted` begins.

    Returns:
        The column index, or None.
    """
    folded = tuple(_fold_cell(cell) for cell in row)
    last = len(folded) - width + 1
    for start in range(max(last, 0)):
        if folded[start : start + width] == wanted:
            return start
    return None


def _fold_cell(value: object) -> str:
    """Fold a header cell.

    Returns:
        The folded label, or an empty string for a blank or numeric cell.
    """
    if value is None or isinstance(value, float):
        return ""
    return fold_label(str(value))


def _slice(row: tuple[object, ...], start: int, width: int) -> tuple[object, ...]:
    """Take `width` cells, padding the end with blanks.

    Returns:
        The cells.
    """
    values = list(row[start : start + width])
    values.extend([None] * (width - len(values)))
    return tuple(values)


def _blank(value: object) -> bool:
    """Return whether a cell ends the table.

    Returns:
        True when the cell is empty.
    """
    if value is None:
        return True
    if isinstance(value, str):
        return value.replace("\xa0", " ").strip() == ""
    return False
