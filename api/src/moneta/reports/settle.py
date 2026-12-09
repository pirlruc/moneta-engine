"""The joint transfer figure. It reads confirmed lines and settlement adjustments."""

from collections.abc import Sequence
from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.models import HouseholdMember, Scope, ScopeShare, SettlementAdjustment
from moneta.reports.columns import Slice
from moneta.reports.ledger import personal_code, slices_between
from moneta.reports.months import month_end

_OPENING = date(2000, 1, 1)


def pair_of(ids: Sequence[UUID]) -> tuple[UUID, UUID] | None:
    """Keep a pair of settlement parties.

    Returns:
        The two ids, oldest first, or None when the count is not two.
    """
    unique = tuple(dict.fromkeys(ids))
    if len(unique) != 2:
        return None
    return unique[0], unique[1]


def transfer_minor(difference: int, paid_by_second: int, paid_by_first: int) -> int:
    """Return what the second adult should transfer.

    Returns:
        A positive amount when the second adult owes the first.
    """
    return paid_by_second - paid_by_first - difference


def joint_transfer(db: DbSession, end: date) -> int | None:
    """Sum the transfer figure through `end`.

    Returns:
        The minor units, or None when the household does not have two adults.
    """
    pair = pair_of(_parties(db))
    if pair is None:
        return None
    scope = personal_code(db, pair[1])
    if scope is None:
        return None
    difference = _differences(slices_between(db, _OPENING, end), scope, _shares(db, pair[1]))
    paid_by_second, paid_by_first = _adjustments(db, end, pair)
    return transfer_minor(difference, paid_by_second, paid_by_first)


def share_on(shares: Sequence[tuple[date, int]], day: date) -> int:
    """Return the share in force on `day`.

    Returns:
        Basis points, or zero when none starts on or before `day`.
    """
    found = 0
    for start, basis in shares:
        if start <= day:
            found = basis
    return found


def _parties(db: DbSession) -> tuple[UUID, ...]:
    """List settlement adults that have a personal scope.

    Returns:
        Their ids, oldest first.
    """
    stmt = (
        select(HouseholdMember.id)
        .join(Scope, Scope.member_id == HouseholdMember.id)
        .where(Scope.kind == "personal", HouseholdMember.is_settlement_party.is_(True))
        .order_by(HouseholdMember.id)
    )
    return tuple(db.scalars(stmt).all())


def _shares(db: DbSession, member_id: UUID) -> tuple[tuple[date, int], ...]:
    """List one adult's joint shares.

    Returns:
        Each start date and its basis points.
    """
    stmt = (
        select(ScopeShare.valid_from, ScopeShare.share_bp)
        .join(Scope, Scope.id == ScopeShare.scope_id)
        .where(Scope.kind == "joint", ScopeShare.member_id == member_id)
        .order_by(ScopeShare.valid_from)
    )
    return tuple((day, basis) for day, basis in db.execute(stmt))


def _differences(parts: Sequence[Slice], scope: str, shares: Sequence[tuple[date, int]]) -> int:
    """Sum monthly differences for one personal scope.

    Returns:
        The signed total.
    """
    months = {part.month for part in parts}
    return sum(_month(parts, month, scope, shares) for month in months)


def _month(
    parts: Sequence[Slice],
    month: date,
    scope: str,
    shares: Sequence[tuple[date, int]],
) -> int:
    """One month of contribution minus the joint share.

    Returns:
        The difference.
    """
    received = _sum(parts, month, scope, "income") + _sum(parts, month, scope, "transfer")
    expenses = _sum(parts, month, scope, "expense")
    joint = -_sum(parts, month, "joint", "expense")
    return received + expenses - joint * share_on(shares, month_end(month)) // 10000


def _sum(parts: Sequence[Slice], month: date, scope: str, kind: str) -> int:
    """Sum one scope and kind in one month.

    Returns:
        The signed total.
    """
    return sum(
        part.amount_minor
        for part in parts
        if part.month == month and part.scope == scope and part.kind == kind
    )


def _adjustments(db: DbSession, end: date, pair: tuple[UUID, UUID]) -> tuple[int, int]:
    """Sum adjustments in each direction through `end`.

    Returns:
        Amounts the second adult paid the first, then the reverse.
    """
    first, second = pair
    paid_by_second = 0
    paid_by_first = 0
    stmt = select(
        SettlementAdjustment.payer_member_id,
        SettlementAdjustment.payee_member_id,
        SettlementAdjustment.amount_minor,
    ).where(SettlementAdjustment.entry_date <= end)
    for payer, payee, amount in db.execute(stmt):
        paid_by_second, paid_by_first = _add(
            (payer, payee, amount),
            (first, second),
            (paid_by_second, paid_by_first),
        )
    return paid_by_second, paid_by_first


def _add(
    row: tuple[object, object, object],
    pair: tuple[UUID, UUID],
    totals: tuple[int, int],
) -> tuple[int, int]:
    """Add one adjustment when it is between the two adults.

    Returns:
        The updated totals.
    """
    payer, payee, amount = row
    first, second = pair
    paid_by_second, paid_by_first = totals
    if not isinstance(amount, int) or isinstance(amount, bool):
        return totals
    if payer == second and payee == first:
        return paid_by_second + amount, paid_by_first
    if payer == first and payee == second:
        return paid_by_second, paid_by_first + amount
    return totals
