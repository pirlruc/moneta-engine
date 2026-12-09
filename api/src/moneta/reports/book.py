"""Turn workbook rows into report facts. Cash and card rows have no scope."""

from moneta.migration.curate import scope_role
from moneta.reports.columns import Slice, month_of
from moneta.reports.kinds import classify
from moneta_contracts.legacy import LegacyContaRow, LegacyWorkbook


def parts_of(book: LegacyWorkbook) -> tuple[tuple[Slice, ...], int]:
    """Read scoped bank rows. Cash and card rows are counted, not added.

    Returns:
        The facts, and how many cash or card rows had no scope.
    """
    ready: list[Slice] = []
    for row in book.conta:
        part = _part(row)
        if part is not None:
            ready.append(part)
    return tuple(ready), len(book.levantamento) + len(book.cartao)


def personal_scopes(book: LegacyWorkbook) -> tuple[str, ...]:
    """Return the personal scope labels on the bank rows, in first-seen order.

    Returns:
        The labels.
    """
    seen: list[str] = []
    for row in book.conta:
        if scope_role(row.scope) == "personal" and row.scope not in seen:
            seen.append(row.scope)
    return tuple(seen)


def share_bp(personal: tuple[str, ...]) -> int:
    """Return the even split the migration records for two adults.

    Returns:
        5000 when there are two personal scopes, otherwise 0.
    """
    if len(personal) == 2:
        return 5000
    return 0


def _part(row: LegacyContaRow) -> Slice | None:
    """Return one fact. An unknown scope or a non-column category is skipped.

    Returns:
        The fact, or None.
    """
    scope = _scope(row.scope)
    kind = classify(row.category)
    if scope is None or kind is None:
        return None
    return Slice(
        month_of(row.value_date),
        scope,
        kind.kind,
        kind.code,
        kind.budget,
        kind.legacy,
        row.amount_minor,
    )


def _scope(label: str) -> str | None:
    """Return `joint` or the personal label.

    Returns:
        The scope, or None when the label is not a known scope.
    """
    role = scope_role(label)
    if role == "joint":
        return "joint"
    if role == "personal":
        return label
    return None
