"""Exact fee-to-parent ratios. Distances are fractions, never floats."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from fractions import Fraction

from moneta_classify.link_model import LinkLine

_DAY = 1


@dataclass(frozen=True)
class RatioBand:
    """A target ratio and how far a candidate may sit from it."""

    target: Fraction
    tolerance: Fraction


def within(child: int, parent: int, band: RatioBand) -> Fraction | None:
    """Return the distance from the target when the parent can host the child.

    Returns:
        The absolute distance, or None when the parent is zero or outside the band.
    """
    if parent == 0:
        return None
    distance = abs(Fraction(abs(child), abs(parent)) - band.target)
    if distance > band.tolerance:
        return None
    return distance


def near(left: date, right: date, days: int) -> bool:
    """Return whether two dates fall inside a closed day window.

    Returns:
        True when the dates differ by at most `days`.
    """
    return abs((left - right).days) <= days


def best_line(
    fee: LinkLine,
    rows: Sequence[tuple[int, LinkLine]],
    taken: set[str],
    band: RatioBand,
    accept: Callable[[LinkLine, LinkLine], bool],
) -> LinkLine | None:
    """Pick the closest accepted line. Ties go to the earlier date, then input order.

    Returns:
        The line, or None when nothing is inside the band.
    """
    search = _Search(fee, band, accept)
    best: tuple[Fraction, date, int, LinkLine] | None = None
    for index, line in rows:
        rank = _rank(line, index, taken, search)
        if rank is None:
            continue
        if best is None or rank[:3] < best[:3]:
            best = rank
    if best is None:
        return None
    return best[3]


Days = dict[tuple[str, date], list[tuple[int, LinkLine]]]


def by_day(rows: Sequence[tuple[int, LinkLine]]) -> Days:
    """Group lines by account and date, so that a fee reads only its neighbours.

    Returns:
        The lines of each account and day, with their input order.
    """
    found: Days = {}
    for index, line in rows:
        found.setdefault((line.key.account_id, line.value_date), []).append((index, line))
    return found


def neighbours(days: Days, fee: LinkLine) -> list[tuple[int, LinkLine]]:
    """Return the lines of the fee's account within a day of it.

    Returns:
        Them, earliest day first.
    """
    account = fee.key.account_id
    steps = range(-_DAY, _DAY + 1)
    return [
        item
        for step in steps
        for item in days.get((account, fee.value_date + timedelta(days=step)), [])
    ]


def same_account_day(fee: LinkLine, line: LinkLine) -> bool:
    """Return whether a line shares the fee's account and sits within a day.

    Returns:
        True for a neighbour on the same account.
    """
    if line.key.account_id != fee.key.account_id:
        return False
    return near(fee.value_date, line.value_date, _DAY)


@dataclass(frozen=True)
class _Search:
    """The fee being matched and the rule that accepts a host."""

    fee: LinkLine
    band: RatioBand
    accept: Callable[[LinkLine, LinkLine], bool]


def _rank(
    line: LinkLine,
    index: int,
    taken: set[str],
    search: _Search,
) -> tuple[Fraction, date, int, LinkLine] | None:
    """Score one candidate.

    Returns:
        The sort key, or None when the line cannot host the fee.
    """
    if line.line_id in taken:
        return None
    if not search.accept(search.fee, line):
        return None
    distance = within(search.fee.amount_minor, line.amount_minor, search.band)
    if distance is None:
        return None
    return (distance, line.value_date, index, line)
