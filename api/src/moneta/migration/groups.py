"""Group consecutive bank rows that belong on one ledger line."""

from collections.abc import Sequence
from datetime import date

from moneta_contracts.enums import TxnType
from moneta_contracts.legacy import LegacyContaRow
from moneta_ingest.normalize import classify_type, description_norm

_ALONE = frozenset({TxnType.FEE, TxnType.TAX, TxnType.FX_FEE})


def group_rows(rows: Sequence[LegacyContaRow]) -> tuple[tuple[LegacyContaRow, ...], ...]:
    """Group rows that share a date, a description, and a sign.

    A fee or tax row is always its own group.

    Returns:
        The groups, in sheet order.
    """
    groups: list[list[LegacyContaRow]] = []
    current: list[LegacyContaRow] = []
    for row in rows:
        if current and not _continues(current[-1], row):
            groups.append(current)
            current = []
        current.append(row)
    if current:
        groups.append(current)
    return tuple(tuple(group) for group in groups)


def split_cutoff(
    group: Sequence[LegacyContaRow],
    cutoff: date | None,
) -> tuple[tuple[LegacyContaRow, ...], tuple[LegacyContaRow, ...]]:
    """Split a group into rows to register and rows to stage.

    A missing cutoff registers every row. A row is staged only when its value
    date is strictly after the cutoff.

    Returns:
        The rows to register, then the rows to stage.
    """
    if cutoff is None:
        return tuple(group), ()
    stay = tuple(row for row in group if row.value_date <= cutoff)
    later = tuple(row for row in group if row.value_date > cutoff)
    return stay, later


def _continues(left: LegacyContaRow, right: LegacyContaRow) -> bool:
    """Return whether these two rows share one ledger line.

    Returns:
        True when the dates, description, and sign match and neither is a fee.
    """
    if _fee(left) or _fee(right):
        return False
    return (
        left.booking_date == right.booking_date
        and left.value_date == right.value_date
        and left.description == right.description
        and (left.amount_minor < 0) == (right.amount_minor < 0)
    )


def _fee(row: LegacyContaRow) -> bool:
    """Return whether the description is a fee or a tax.

    Returns:
        True for a fee, a tax, or an FX fee.
    """
    kind = classify_type(description_norm(row.description), row.amount_minor)
    return kind in _ALONE
