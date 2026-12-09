"""One adult's month, including that adult's share of joint spending."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from moneta.reports.columns import Slice
from moneta.reports.joint import joint_months

_RECEIVED = frozenset({"income", "transfer"})


@dataclass(frozen=True)
class MemberMonth:
    """The signed month for one personal scope."""

    month: date
    scope: str
    received: int
    own: int
    share: int
    expenses: int
    difference: int


def member_months(
    parts: Sequence[Slice],
    scope: str,
    *,
    legacy: bool,
    share_bp: int,
) -> tuple[MemberMonth, ...]:
    """Build one row per month this scope, or the joint total, touches.

    Returns:
        The months, oldest first.
    """
    months = _months(parts, scope, legacy)
    return tuple(_month(month, parts, scope, legacy, share_bp) for month in months)


def _months(parts: Sequence[Slice], scope: str, legacy: bool) -> tuple[date, ...]:
    """Return months with personal activity or joint spending.

    Returns:
        The months, oldest first.
    """
    found = {part.month for part in parts if _counts(part, scope, legacy)}
    return tuple(sorted(found))


def _counts(part: Slice, scope: str, legacy: bool) -> bool:
    """Return whether this part can change the member's month."""
    if part.scope == "joint" and part.kind == "expense":
        return not (legacy and not part.legacy)
    return part.scope == scope and part.kind in _RECEIVED.union({"expense"})


def _month(
    month: date,
    parts: Sequence[Slice],
    scope: str,
    legacy: bool,
    share_bp: int,
) -> MemberMonth:
    """Add one month.

    Returns:
        The month.
    """
    received = _signed(parts, month, scope, _RECEIVED)
    own = -_signed(parts, month, scope, frozenset({"expense"}))
    share = _joint_total(parts, month, legacy) * share_bp // 10_000
    expenses = -(own + share)
    return MemberMonth(month, scope, received, own, share, expenses, received + expenses)


def _signed(parts: Sequence[Slice], month: date, scope: str, kinds: frozenset[str]) -> int:
    """Return the stored sum for one scope and month.

    Returns:
        The minor units.
    """
    return sum(
        part.amount_minor
        for part in parts
        if part.month == month and part.scope == scope and part.kind in kinds
    )


def _joint_total(parts: Sequence[Slice], month: date, legacy: bool) -> int:
    """Return joint spending for one month.

    Returns:
        The positive total, or zero when the month has no joint column.
    """
    for row in joint_months(parts, legacy=legacy):
        if row.month == month:
            return row.total
    return 0
