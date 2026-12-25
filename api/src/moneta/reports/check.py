"""Say what a migration of a workbook would do, in counts. Nothing is stored.

No description, amount, or label of the workbook is printed.
"""

from collections import Counter

from moneta.migration.curate import category_names, scope_labels, unknown_scopes
from moneta.migration.groups import group_rows
from moneta.migration.routes import routed
from moneta.migration.tally import table_lines
from moneta.reports.kinds import standard
from moneta.reports.match import match_lines
from moneta.reports.series import all_series, facts_of
from moneta_contracts.legacy import LegacyWorkbook
from moneta_ingest.legacy_grid import load_grids
from moneta_ingest.legacy_workbook import survey


def check_lines(data: bytes) -> tuple[tuple[str, ...], bool]:
    """Read a workbook and compare its sheets with what its rows add up to.

    Returns:
        The lines, and whether a migration would be refused.
    """
    book = survey(data)
    unknown = _unknown_categories(book)
    scopes = len(unknown_scopes(scope_labels(book)))
    lines = (
        *table_lines(book),
        *_shape(book),
        f"unknown_category {unknown}",
        f"unknown_scope {scopes}",
        *match_lines(load_grids(data), all_series(facts_of(book))),
    )
    return lines, bool(book.faults or unknown or scopes)


def _unknown_categories(book: LegacyWorkbook) -> int:
    """Count the names that are not in the standard list, such as a child's.

    Returns:
        The number of names.
    """
    return sum(1 for name in category_names(book) if not standard(name))


def _shape(book: LegacyWorkbook) -> tuple[str, ...]:
    """Count the ledger lines, the split ones, and the accounts of withdrawal rows.

    Returns:
        The lines.
    """
    groups = group_rows(book.conta)
    split = sum(1 for group in groups if len(group) > 1)
    routes = Counter(routed(row.description)[0] for row in book.levantamento)
    return (
        f"lines tbConta {len(groups)}",
        f"lines tbConta.split {split}",
        *(f"route {name} {routes[name]}" for name in ("Cash", "Cetelem", "Plutus")),
    )
