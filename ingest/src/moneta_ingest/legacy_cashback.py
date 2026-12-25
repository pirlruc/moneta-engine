"""Read the sheet that holds the programme blocks side by side."""

from collections.abc import Callable, Sequence

from moneta_contracts.legacy import LegacyAnomaly, LegacyCashbackRow
from moneta_ingest.folding import fold_label
from moneta_ingest.legacy_grid import Grid
from moneta_ingest.legacy_layout import (
    BLOCK_COLUMNS,
    BLOCK_TITLES,
    CASHBACK_SHEET,
    PROGRAMMES,
    SUMMARY,
)
from moneta_ingest.legacy_rows import Cells, Skip, as_money, blank, chars, exact_cents, rounded
from moneta_ingest.legacy_tables import Report, sheet_named

_EMPTY = frozenset({"", "-"})


def read_cashback(grids: Sequence[Grid], report: Report) -> list[LegacyCashbackRow]:
    """Read the programme blocks. The summary block gives one anomaly and no row.

    Returns:
        The rows of every programme.
    """
    grid = sheet_named(grids, (CASHBACK_SHEET,))
    if grid is None:
        return []
    report.seen = True
    if not _headed(grid, report):
        return []
    rows: list[LegacyCashbackRow] = []
    for programme, start in PROGRAMMES:
        block = _block(grid, programme, start, report)
        if not block:
            report.fault(CASHBACK_SHEET, "no_rows", f"{programme}.")
        rows.extend(block)
    _summary(grid, report)
    return rows


def _headed(grid: Grid, report: Report) -> bool:
    """Check the programme names on the first row and the labels on the second.

    Returns:
        Whether every block is where it is expected.
    """
    names = grid.rows[0] if grid.rows else ()
    titles = grid.rows[1] if len(grid.rows) > 1 else ()
    for programme, start in PROGRAMMES:
        if _folded(names, start) != fold_label(programme):
            report.fault(CASHBACK_SHEET, "layout_unrecognized", programme)
            return False
        column = _wrong_title(titles, programme, start)
        if column:
            report.fault(CASHBACK_SHEET, "layout_unrecognized", f"{programme}.{column}")
            return False
    return True


def _wrong_title(titles: tuple[object, ...], programme: str, start: int) -> str:
    """Name the first label of a block that is not where it is expected. It may say more.

    Returns:
        The label, or an empty string when all four are in place.
    """
    for title, offset in zip(BLOCK_TITLES, BLOCK_COLUMNS[programme], strict=True):
        if not _folded(titles, start + offset).startswith(fold_label(title)):
            return title
    return ""


def _folded(row: tuple[object, ...], index: int) -> str:
    """Fold one header cell.

    Returns:
        The label, or an empty string.
    """
    return fold_label(chars(row[index])) if index < len(row) else ""


def _block(grid: Grid, programme: str, start: int, report: Report) -> list[LegacyCashbackRow]:
    """Read one block to the bottom of the sheet.

    Returns:
        The rows.
    """
    rows: list[LegacyCashbackRow] = []
    offsets = BLOCK_COLUMNS[programme]
    titles = tuple(f"{programme}.{title}" for title in BLOCK_TITLES)
    for index, raw in enumerate(grid.rows[2:], start=3):
        values = tuple(
            raw[start + offset] if start + offset < len(raw) else None for offset in offsets
        )
        if all(blank(value) for value in values[:3]):
            continue
        cells = Cells(CASHBACK_SHEET, index, values, titles)
        try:
            rows.append(_BUILD[programme](cells))
            report.notes.extend(cells.notes)
        except Skip as skipped:
            report.anomalies.append(skipped.anomaly)
    return rows


def _cetelem(cells: Cells) -> LegacyCashbackRow:
    """Build a row that holds a purchase as a debit, and its cashback in euros.

    Returns:
        The row.
    """
    return _build(cells, -cells.money(2), _euros(cells))


def _curve(cells: Cells) -> LegacyCashbackRow:
    """Build a row whose mark says that the amount itself is the cashback.

    The purchase is not in the block, so its amount is zero.

    Returns:
        The row.

    Raises:
        Skip: There is no mark. The row spends cashback and earns none.
    """
    if blank(cells.value(3)):
        raise Skip(cells.refusal("not_cashback", 3))
    return _build(cells, 0, cells.money(2))


def _plutus(cells: Cells) -> LegacyCashbackRow:
    """Build a row that holds a purchase as a debit, and its cashback as a rate.

    The reward was paid in tokens. Their number and price give the same euros.

    Returns:
        The row.

    Raises:
        Skip: The rate is not between zero and one.
    """
    spent = -cells.money(2)
    cents = exact_cents(cells.value(3))
    if cents is None or not 0 <= cents <= 100:
        raise Skip(cells.refusal("bad_amount", 3))
    return _build(cells, spent, rounded(spent * cents / 100))


def _build(cells: Cells, amount_minor: int, cashback_minor: int) -> LegacyCashbackRow:
    """Build one programme row. The programme is the first word of the labels.

    Returns:
        The row.
    """
    return LegacyCashbackRow(
        row_no=cells.row,
        booking_date=cells.day(0),
        description=cells.description(1),
        amount_minor=amount_minor,
        cashback_minor=cashback_minor,
        programme=cells.titles[0].partition(".")[0],
    )


def _euros(cells: Cells) -> int:
    """Read cashback in euros. An empty cell is zero, and a longer fraction is rounded.

    Returns:
        Minor units.
    """
    value = cells.value(3)
    if value is None or (isinstance(value, str) and chars(value) in _EMPTY):
        cells.note("empty_cashback", 3)
        return 0
    cents = exact_cents(value)
    if cents is None:
        return cells.money(3)
    if as_money(value) is None:
        cells.note("rounded_cashback", 3)
    return rounded(cents)


_BUILD: dict[str, Callable[[Cells], LegacyCashbackRow]] = {
    "Cetelem": _cetelem,
    "Curve": _curve,
    "Plutus": _plutus,
}


def _summary(grid: Grid, report: Report) -> None:
    """Say once that the summary block is not imported."""
    name, start = SUMMARY
    if _folded(grid.rows[0], start) == fold_label(name):
        report.anomalies.append(
            LegacyAnomaly(table=f"{CASHBACK_SHEET}.{name}", row=1, code="not_imported")
        )
