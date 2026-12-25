"""Read the reference income of the settlement sheet and the scope list."""

from collections.abc import Sequence
from datetime import date

from moneta_contracts.legacy import LegacyAdjustment, LegacyAnomaly
from moneta_ingest.folding import fold_label
from moneta_ingest.legacy_grid import Grid
from moneta_ingest.legacy_layout import JOINT_SHEET, REFERENCE_LABEL, SCOPE_SHEET, SCOPE_TITLES
from moneta_ingest.legacy_rows import Cells, Skip, as_money, blank, chars
from moneta_ingest.legacy_tables import Report, sheet_named

_AJUDA = "Ajuda"


def read_reference(grids: Sequence[Grid], report: Report) -> list[LegacyAdjustment]:
    """Read the monthly reference income beside its label.

    One-off settlement amounts are typed inside cells of this sheet. Nothing
    says which, so none is read and one anomaly says so.

    Returns:
        The reference income, or nothing when there is no settlement sheet.
    """
    grid = sheet_named(grids, (JOINT_SHEET,))
    if grid is None:
        return []
    report.seen = True
    report.anomalies.append(LegacyAnomaly(table=JOINT_SHEET, row=1, code="unread"))
    found = _labelled(grid)
    if found is None:
        report.fault(JOINT_SHEET, "no_rows", REFERENCE_LABEL)
        return []
    row, amount = found
    return [LegacyAdjustment(row_no=row, label=REFERENCE_LABEL, amount_minor=amount)]


def read_scopes(grids: Sequence[Grid], report: Report) -> tuple[list[str], date | None]:
    """Read the scope list and the first start date.

    Returns:
        The scope labels and the start date. Both are empty when the list is not found.
    """
    found = _scope_header(grids)
    if found is None:
        if sheet_named(grids, (SCOPE_SHEET,)) is not None:
            report.anomalies.append(
                LegacyAnomaly(table=_AJUDA, row=1, code="unread", column=SCOPE_TITLES[1])
            )
        return [], None
    report.seen = True
    grid, header, start = found
    labels: list[str] = []
    first: date | None = None
    for index, raw in enumerate(grid.rows[header + 1 :], start=header + 2):
        values = raw[start : start + len(SCOPE_TITLES)]
        if not values or blank(values[0]):
            break
        try:
            label, day = _scope(Cells(_AJUDA, index, values, SCOPE_TITLES))
        except Skip as skipped:
            report.anomalies.append(skipped.anomaly)
            continue
        labels.append(label)
        first = first or day
    return labels, first


def _labelled(grid: Grid) -> tuple[int, int] | None:
    """Find the amount that follows the reference label on its row.

    Returns:
        The row number and the amount, or None.
    """
    wanted = fold_label(REFERENCE_LABEL)
    for number, row in enumerate(grid.rows, start=1):
        for index, cell in enumerate(row):
            if fold_label(chars(cell)) == wanted:
                beside = next((item for item in row[index + 1 :] if not blank(item)), None)
                amount = as_money(beside)
                return None if amount is None else (number, amount)
    return None


def _scope_header(grids: Sequence[Grid]) -> tuple[Grid, int, int] | None:
    """Find the header of the scope list.

    Returns:
        The sheet, the header row, and the first column, or None.
    """
    wanted = tuple(fold_label(title) for title in SCOPE_TITLES)
    for grid in grids:
        for index, row in enumerate(grid.rows):
            folded = tuple(fold_label(chars(cell)) for cell in row)
            for start in range(len(folded) - 1):
                if folded[start : start + 2] == wanted:
                    return grid, index, start
    return None


def _scope(cells: Cells) -> tuple[str, date | None]:
    """Read one scope label and an optional start date.

    Returns:
        The label and date.
    """
    return cells.text(0), cells.optional_day(1)
