"""Find a movement table by its sheet or its header words, and read its rows."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from moneta_contracts.legacy import LegacyAnomaly, LegacyContaRow, LegacyFault, LegacySpendRow
from moneta_ingest.folding import fold_label
from moneta_ingest.legacy_grid import Grid
from moneta_ingest.legacy_layout import Table
from moneta_ingest.legacy_rows import Cells, Skip, blank, chars

_Row = LegacyContaRow | LegacySpendRow
# The header is on the first row. A few rows of titles above it are tolerated.
_HEADER_ROWS = 10


@dataclass
class Report:
    """What the sheets of one workbook gave besides rows."""

    anomalies: list[LegacyAnomaly] = field(default_factory=list)
    notes: list[LegacyAnomaly] = field(default_factory=list)
    faults: list[LegacyFault] = field(default_factory=list)
    seen: bool = False

    def fault(self, table: str, code: str, column: str = "") -> None:
        """Record a present sheet that could not be read."""
        self.faults.append(LegacyFault(table=table, code=code, column=column))


@dataclass(frozen=True)
class _Found:
    """A header: its sheet, row, and first column."""

    grid: Grid
    index: int
    start: int


def sheet_named(grids: Sequence[Grid], names: Sequence[str]) -> Grid | None:
    """Return the sheet with one of these names.

    Returns:
        The sheet, or None.
    """
    wanted = {fold_label(name) for name in names}
    return next((grid for grid in grids if fold_label(grid.name) in wanted), None)


def read_table[T: _Row](
    grids: Sequence[Grid],
    table: Table,
    build: Callable[[Cells], T],
    report: Report,
) -> list[T]:
    """Read one table. A present sheet that gives no row is a fault.

    Returns:
        The rows.
    """
    named = sheet_named(grids, table.sheets)
    found = _locate(grids if named is None else (named,), table)
    if found is None:
        if named is not None:
            report.fault(table.table, "layout_unrecognized", _missing(named, table))
        return []
    report.seen = True
    rows = _body(found, table, build, report)
    if not rows:
        report.fault(table.table, "no_rows")
    return rows


def header_at(row: tuple[object, ...], start: int, table: Table) -> bool:
    """Return whether the header words of this table begin at `start`.

    Returns:
        True when every matched position carries its label.
    """
    return all(
        _label(row, start + position) == fold_label(table.titles[position])
        for position in table.matched
    )


def _locate(grids: Sequence[Grid], table: Table) -> _Found | None:
    """Find the header row.

    Returns:
        The header, or None.
    """
    for grid in grids:
        for index, row in enumerate(grid.rows[:_HEADER_ROWS]):
            for start in range(len(row)):
                if header_at(row, start, table):
                    return _Found(grid, index, start)
    return None


def _missing(grid: Grid, table: Table) -> str:
    """Name the first header word the sheet does not carry.

    Returns:
        The expected label.
    """
    first = grid.rows[0] if grid.rows else ()
    for position in table.matched:
        if _label(first, position) != fold_label(table.titles[position]):
            return table.titles[position]
    return table.titles[0]


def _label(row: tuple[object, ...], index: int) -> str:
    """Fold one header cell.

    Returns:
        The label, or an empty string.
    """
    return fold_label(chars(row[index])) if index < len(row) else ""


def _body[T: _Row](
    found: _Found,
    table: Table,
    build: Callable[[Cells], T],
    report: Report,
) -> list[T]:
    """Read every row under the header. A blank row does not end the table.

    Returns:
        The rows that could be read.
    """
    rows: list[T] = []
    width = len(table.titles)
    for offset, raw in enumerate(found.grid.rows[found.index + 1 :]):
        values = raw[found.start : found.start + width]
        cells = Cells(table.table, found.index + offset + 2, values, table.titles)
        if all(blank(value) for value in values[:4]):
            _blank_row(cells, report)
            continue
        try:
            rows.append(build(cells))
            report.notes.extend(cells.notes)
        except Skip as skipped:
            report.anomalies.append(skipped.anomaly)
    return rows


def _blank_row(cells: Cells, report: Report) -> None:
    """Count a row that has values only further right."""
    if any(not blank(value) for value in cells.values):
        report.anomalies.append(LegacyAnomaly(table=cells.table, row=cells.row, code="blank_row"))
