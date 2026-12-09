"""Turn monthly totals into the report document. Nothing is stored."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from moneta.reports.columns import Slice, stamp
from moneta.reports.joint import JointMonth, joint_months
from moneta.reports.member import MemberMonth, member_months


@dataclass(frozen=True)
class JointView:
    """How one joint report is grouped and labelled."""

    legacy: bool
    group: str
    pending: tuple[int, int]
    labels: dict[str, dict[str, str]]


def joint_document(parts: Sequence[Slice], view: JointView) -> dict[str, object]:
    """Build the joint report.

    Returns:
        Periods, category totals, and the pending figure.
    """
    folded = _fold_joint(joint_months(parts, legacy=view.legacy), view.group, view.labels)
    return _document(view.legacy, view.group, view.pending, folded)


@dataclass(frozen=True)
class MemberView:
    """How one adult's report is grouped."""

    scope: str
    legacy: bool
    group: str
    share: int
    pending: tuple[int, int]


def member_document(parts: Sequence[Slice], view: MemberView) -> dict[str, object]:
    """Build one adult's report.

    Returns:
        Periods and the pending figure.
    """
    months = member_months(parts, view.scope, legacy=view.legacy, share_bp=view.share)
    folded = _fold_member(months, view.group)
    return _document(view.legacy, view.group, view.pending, folded)


def _document(
    legacy: bool,
    group: str,
    pending: tuple[int, int],
    periods: list[dict[str, object]],
) -> dict[str, object]:
    """Wrap periods with the mode and the pending figure.

    Returns:
        The document.
    """
    mode = "legacy" if legacy else "corrected"
    return {
        "mode": mode,
        "group": group,
        "pending": {"count": pending[0], "total_minor": pending[1]},
        "periods": periods,
    }


def _fold_joint(
    months: Sequence[JointMonth],
    group: str,
    labels: dict[str, dict[str, str]],
) -> list[dict[str, object]]:
    """Add months into the requested groups.

    Returns:
        The periods, oldest first.
    """
    order: list[str] = []
    totals: dict[str, dict[str, int]] = {}
    for month in months:
        key = period_key(month.month, group)
        if key not in totals:
            order.append(key)
            totals[key] = {}
        bucket = totals[key]
        for code, amount in month.categories:
            bucket[code] = bucket.get(code, 0) + amount
    return [_joint_period(key, totals[key], labels) for key in order]


def _joint_period(
    key: str,
    amounts: dict[str, int],
    labels: dict[str, dict[str, str]],
) -> dict[str, object]:
    """Describe one joint period.

    Returns:
        The period.
    """
    categories = [
        {"code": code, "label": labels.get(code, {}), "amount_minor": amounts[code]}
        for code in sorted(amounts)
    ]
    return {"period": key, "categories": categories, "total_minor": sum(amounts.values())}


def _fold_member(months: Sequence[MemberMonth], group: str) -> list[dict[str, object]]:
    """Add an adult's months into the requested groups.

    Returns:
        The periods, oldest first.
    """
    order: list[str] = []
    totals: dict[str, list[int]] = {}
    for month in months:
        key = period_key(month.month, group)
        if key not in totals:
            order.append(key)
            totals[key] = [0, 0, 0, 0, 0]
        _add(totals[key], month)
    return [_member_period(key, totals[key]) for key in order]


def _add(bucket: list[int], month: MemberMonth) -> None:
    """Add one month into a group bucket."""
    bucket[0] += month.received
    bucket[1] += month.own
    bucket[2] += month.share
    bucket[3] += month.expenses
    bucket[4] += month.difference


def _member_period(key: str, amounts: Sequence[int]) -> dict[str, object]:
    """Describe one member period.

    Returns:
        The period.
    """
    return {
        "period": key,
        "received_minor": amounts[0],
        "own_minor": amounts[1],
        "share_minor": amounts[2],
        "expenses_minor": amounts[3],
        "difference_minor": amounts[4],
    }


def period_key(month: date, group: str) -> str:
    """Name the group that contains a month.

    Returns:
        A month, a semester, or a year.
    """
    if group == "year":
        return f"{month.year:04d}"
    if group == "semester":
        half = 1 if month.month <= 6 else 2
        return f"{month.year:04d}-H{half}"
    return stamp(month)
