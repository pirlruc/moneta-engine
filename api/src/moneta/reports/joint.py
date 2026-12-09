"""Joint monthly category totals. Nothing is stored."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from moneta.reports.columns import Slice


@dataclass(frozen=True)
class JointMonth:
    """Spending by category for one month. Amounts are positive."""

    month: date
    categories: tuple[tuple[str, int], ...]
    total: int


def joint_months(parts: Sequence[Slice], *, legacy: bool) -> tuple[JointMonth, ...]:
    """Add joint expense parts, dropping columns the old sheet omitted.

    Returns:
        One month for each month that still has a column, oldest first.
    """
    chosen = tuple(part for part in parts if _kept(part, legacy=legacy))
    months = tuple(sorted({part.month for part in chosen}))
    return tuple(_month(month, chosen) for month in months)


def _kept(part: Slice, *, legacy: bool) -> bool:
    """Return whether this part is a joint expense column in this mode."""
    if part.scope != "joint" or part.kind != "expense":
        return False
    return not (legacy and not part.legacy)


def _month(month: date, parts: Sequence[Slice]) -> JointMonth:
    """Add one month.

    Returns:
        The month.
    """
    codes = tuple(sorted({part.code for part in parts if part.month == month}))
    categories = tuple((code, _spend(parts, month, code)) for code in codes)
    return JointMonth(month, categories, sum(amount for _code, amount in categories))


def _spend(parts: Sequence[Slice], month: date, code: str) -> int:
    """Return spending for one column. A stored debit is negative.

    Returns:
        The positive spending.
    """
    signed = sum(part.amount_minor for part in parts if part.month == month and part.code == code)
    return -signed
