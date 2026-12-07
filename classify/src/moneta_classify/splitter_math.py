"""Largest-remainder shares on exact fractions. No floats."""

from collections.abc import Sequence
from fractions import Fraction


def largest_remainder(quotas: Sequence[Fraction]) -> list[int]:
    """Give each quota its whole units, then hand out spare units.

    Ties go to the earlier quota. The amounts sum to the whole part of the
    quotas, so a later remainder can keep the fractional unit.

    Returns:
        One non-negative integer per quota.
    """
    floors = [quota.numerator // quota.denominator for quota in quotas]
    exact = sum(quotas, start=Fraction(0))
    spare = exact.numerator // exact.denominator - sum(floors)
    fractions = [quota - floors[index] for index, quota in enumerate(quotas)]
    order = sorted(range(len(quotas)), key=lambda index: (-fractions[index], index))
    amounts = list(floors)
    for index in order[:spare]:
        amounts[index] += 1
    return amounts
