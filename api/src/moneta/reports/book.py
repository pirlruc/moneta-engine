"""Turn workbook rows into report facts."""

from datetime import date

from moneta.migration.curate import scope_role
from moneta.reports.columns import Slice, month_of
from moneta.reports.kinds import classify
from moneta_contracts.legacy import LegacyWorkbook


def parts_of(book: LegacyWorkbook) -> tuple[tuple[Slice, ...], int]:
    """Read the movements of every table. Spending is positive in the cash and card sheets.

    Returns:
        The facts, and how many cash or card rows had no category and were not added.
    """
    ready = [_part(row.value_date, row.scope, row.category, row.amount_minor) for row in book.conta]
    spent = (*book.levantamento, *book.cartao)
    ready.extend(
        _part(row.booking_date, row.scope, row.category, -row.amount_minor)
        for row in spent
        if row.category
    )
    without = sum(1 for row in spent if not row.category)
    return tuple(part for part in ready if part is not None), without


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


def _part(day: date, label: str, category: str, amount: int) -> Slice | None:
    """Return one fact. An unknown scope or a non-column category is skipped.

    Returns:
        The fact, or None.
    """
    scope = _scope(label)
    kind = classify(category)
    if scope is None or kind is None:
        return None
    return Slice(month_of(day), scope, kind.kind, kind.code, kind.budget, kind.legacy, amount)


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
