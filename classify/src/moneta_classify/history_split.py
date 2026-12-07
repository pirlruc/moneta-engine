"""Stable splits copied from confirmed lines of one merchant."""

from collections import defaultdict
from collections.abc import Sequence

from moneta_classify.history_types import PastLine, PastPart

_MIN_SHARE_NUM = 4
_MIN_SHARE_DEN = 5
_FIXED_CENTS = 1
_RATIO_BP = 200
_BP = 10_000


def stable_parts(lines: Sequence[PastLine]) -> tuple[tuple[PastPart, ...], int] | None:
    """Return a repeated split when at least 80% of the lines share it.

    Returns:
        The median parts and how many lines share them, or nothing.
    """
    groups = _groups(lines)
    if not groups:
        return None
    members = _largest(groups)
    if len(members) * _MIN_SHARE_DEN < len(lines) * _MIN_SHARE_NUM:
        return None
    if not (_fixed(members) or _ratios(members)):
        return None
    return _reference(members), len(members)


def _groups(lines: Sequence[PastLine]) -> dict[tuple[tuple[str, str, str], ...], list[PastLine]]:
    """Group multi-part lines that carry the same labels in the same order.

    Returns:
        Members keyed by their label signature.
    """
    groups: dict[tuple[tuple[str, str, str], ...], list[PastLine]] = defaultdict(list)
    for line in lines:
        if len(line.parts) >= 2:
            groups[_signature(line)].append(line)
    return groups


def _signature(line: PastLine) -> tuple[tuple[str, str, str], ...]:
    """Return the labels of a line in part order.

    Returns:
        One `(scope, category, subcategory)` triple per part.
    """
    return tuple(_label(part) for part in line.parts)


def _label(part: PastPart) -> tuple[str, str, str]:
    """Return the label triple of one part.

    Returns:
        Scope, category, and subcategory, with an empty subcategory when absent.
    """
    return (part.scope_code, part.category_code, part.subcategory_code or "")


def _largest(groups: dict[tuple[tuple[str, str, str], ...], list[PastLine]]) -> list[PastLine]:
    """Return the biggest group. Ties break toward the later signature.

    Returns:
        The members of the chosen group.
    """
    signature = max(groups, key=lambda key: (len(groups[key]), key))
    return groups[signature]


def _fixed(members: Sequence[PastLine]) -> bool:
    """Each part amount stays within one cent of that part's median.

    Returns:
        True when every part position is that close.
    """
    width = len(members[0].parts)
    return all(_within(_amounts(members, index), _FIXED_CENTS) for index in range(width))


def _ratios(members: Sequence[PastLine]) -> bool:
    """Each part's share stays within two percentage points of its median.

    Returns:
        True when every part position is that close.
    """
    width = len(members[0].parts)
    return all(_within(_points(members, index), _RATIO_BP) for index in range(width))


def _amounts(members: Sequence[PastLine], index: int) -> list[int]:
    """Return the absolute minor units of one part position.

    Returns:
        One magnitude per line.
    """
    return [abs(line.parts[index].amount_minor) for line in members]


def _points(members: Sequence[PastLine], index: int) -> list[int]:
    """Return one part's share of its line, in basis points.

    Returns:
        One share per line.
    """
    return [_share(line, index) for line in members]


def _share(line: PastLine, index: int) -> int:
    """Return one part's share of the line, in basis points.

    Returns:
        The floored share. A zero line contributes zero.
    """
    total = sum(abs(part.amount_minor) for part in line.parts)
    if total == 0:
        return 0
    return abs(line.parts[index].amount_minor) * _BP // total


def _within(values: list[int], tolerance: int) -> bool:
    """Compare every value with the median.

    Returns:
        True when each value is within `tolerance` of the median.
    """
    ordered = sorted(values)
    middle = ordered[len(ordered) // 2]
    return all(abs(value - middle) <= tolerance for value in ordered)


def _reference(members: Sequence[PastLine]) -> tuple[PastPart, ...]:
    """Build parts whose amounts are the median magnitude at each position.

    Returns:
        One part per position, using the labels of the first line.
    """
    width = len(members[0].parts)
    parts: list[PastPart] = []
    for index in range(width):
        sample = members[0].parts[index]
        amounts = sorted(abs(line.parts[index].amount_minor) for line in members)
        parts.append(
            PastPart(
                scope_code=sample.scope_code,
                category_code=sample.category_code,
                subcategory_code=sample.subcategory_code,
                amount_minor=amounts[len(amounts) // 2],
            )
        )
    return tuple(parts)
