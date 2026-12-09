"""Find a short subset of staged amounts that sums to a new line."""

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True, order=True)
class Part:
    """One staged amount. Order is the row number, then the amount."""

    row_no: int
    amount_minor: int


def matching_subset(parts: Sequence[Part], target: int) -> tuple[Part, ...] | None:
    """Return the shortest subset of at most eight parts that sums to `target`.

    Parts after the first eight, in row order, are not searched. Equal-length
    matches keep the earlier rows.

    Returns:
        The parts, or None when no subset sums to the target.
    """
    chosen = tuple(sorted(parts)[:8])
    best: tuple[Part, ...] | None = None
    width = len(chosen)
    for mask in range(1, 1 << width):
        picked = tuple(part for index, part in enumerate(chosen) if mask & (1 << index))
        if sum(item.amount_minor for item in picked) == target:
            best = _prefer(best, picked)
    return best


def _prefer(best: tuple[Part, ...] | None, picked: tuple[Part, ...]) -> tuple[Part, ...]:
    """Keep the shorter subset, then the earlier rows.

    Returns:
        The subset to remember.
    """
    if best is None or len(picked) < len(best):
        return picked
    if len(picked) == len(best) and picked < best:
        return picked
    return best
