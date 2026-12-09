"""Print monthly totals. The lines name columns and amounts, not descriptions."""

from collections.abc import Sequence
from datetime import date

from moneta.reports.columns import Slice, stamp
from moneta.reports.joint import JointMonth, joint_months
from moneta.reports.member import member_months


def report_lines(
    parts: Sequence[Slice],
    personal: Sequence[str],
    unscoped: int,
    share_bp: int,
) -> tuple[str, ...]:
    """Build the terminal lines for one workbook.

    Returns:
        Joint columns, then each personal scope, then the unscoped count.
    """
    lines = _joint(parts)
    for index, scope in enumerate(personal, start=1):
        lines.extend(_member(parts, scope, share_bp, index))
    lines.append(f"unscoped {unscoped}")
    return tuple(lines)


def _joint(parts: Sequence[Slice]) -> list[str]:
    """Return legacy and corrected joint columns, and the difference.

    Returns:
        The lines.
    """
    legacy = _amounts(joint_months(parts, legacy=True))
    lines: list[str] = []
    for month in joint_months(parts, legacy=False):
        for code, amount in month.categories:
            lines.extend(_pair(month.month, code, amount, legacy.get((month.month, code), 0)))
    return lines


def _pair(month: date, code: str, corrected: int, legacy: int) -> tuple[str, ...]:
    """Return the corrected, legacy, and delta lines for one cell.

    Returns:
        Two lines, or three when the modes differ.
    """
    text = stamp(month)
    rows = (
        f"joint corrected {code} {text} {corrected}",
        f"joint legacy {code} {text} {legacy}",
    )
    if corrected == legacy:
        return rows
    return (*rows, f"joint delta {code} {text} {corrected - legacy}")


def _amounts(months: Sequence[JointMonth]) -> dict[tuple[object, str], int]:
    """Index legacy amounts by month and column.

    Returns:
        The index.
    """
    found: dict[tuple[object, str], int] = {}
    for month in months:
        for code, amount in month.categories:
            found[month.month, code] = amount
    return found


def _member(parts: Sequence[Slice], scope: str, share_bp: int, index: int) -> tuple[str, ...]:
    """Return the legacy and corrected member lines for one scope.

    Returns:
        The lines. The scope label is not included.
    """
    lines: list[str] = []
    legacy = {row.month: row for row in member_months(parts, scope, legacy=True, share_bp=share_bp)}
    corrected = member_months(parts, scope, legacy=False, share_bp=share_bp)
    for row in corrected:
        other = legacy.get(row.month)
        share = 0 if other is None else other.share
        difference = 0 if other is None else other.difference
        text = stamp(row.month)
        lines.append(f"member {index} corrected share {text} {row.share}")
        lines.append(f"member {index} legacy share {text} {share}")
        lines.append(f"member {index} corrected difference {text} {row.difference}")
        lines.append(f"member {index} legacy difference {text} {difference}")
    return tuple(lines)
