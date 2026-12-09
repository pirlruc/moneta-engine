"""Pure totals for the dashboard, the annual history, and a trend."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from fractions import Fraction

from moneta.reports.columns import stamp
from moneta.reports.months import iter_months, shift_month

_WINDOW = 12


@dataclass(frozen=True)
class Spend:
    """One confirmed amount in a month."""

    month: date
    kind: str
    code: str
    amount_minor: int


@dataclass(frozen=True)
class Aside:
    """Figures that are not category rows."""

    cashback_minor: int
    pending: tuple[int, int]
    transfer_minor: int | None
    unexplained_minor: int


@dataclass(frozen=True)
class Dash:
    """The figures a dashboard month is drawn from."""

    month: date
    rows: tuple[Spend, ...]
    labels: dict[str, dict[str, str]]
    aside: Aside
    imports: tuple[dict[str, object], ...]
    merchants: tuple[dict[str, object], ...]


def rate_bp(savings: int, income: int) -> int:
    """Return savings over income, in basis points.

    Returns:
        Zero when income is zero.
    """
    if income == 0:
        return 0
    return int(Fraction(savings, income) * 10000)


def dashboard_document(facts: Dash) -> dict[str, object]:
    """Build the dashboard for one month.

    Returns:
        The document. Pending rows stay out of the totals.
    """
    income = _kind(facts.rows, facts.month, "income")
    expenses = _kind(facts.rows, facts.month, "expense")
    savings = income + expenses
    return {
        "month": stamp(facts.month),
        "income_minor": income,
        "expenses_minor": expenses,
        "savings_minor": savings,
        "savings_rate_bp": rate_bp(savings, income),
        "invested_minor": -_kind(facts.rows, facts.month, "investment"),
        "cashback_minor": facts.aside.cashback_minor,
        "pending": _pending(facts.aside.pending),
        "categories": _categories(facts),
        "months": _months(facts),
        "transfer_minor": facts.aside.transfer_minor,
        "unexplained_cash_minor": facts.aside.unexplained_minor,
        "imports": list(facts.imports),
        "merchants": list(facts.merchants),
    }


def annual_document(
    rows: Sequence[Spend],
    labels: dict[str, dict[str, str]],
    pending: tuple[int, int],
) -> dict[str, object]:
    """Build yearly expense totals.

    Returns:
        One entry per year that has an expense.
    """
    return {"pending": _pending(pending), "years": _years(rows, labels)}


def trend_document(
    amounts: dict[date, int],
    start: date,
    end: date,
    pending: tuple[int, int],
) -> dict[str, object]:
    """Build a monthly series. A month with no rows is zero.

    Returns:
        The series and the pending figure.
    """
    points = [
        {"period": stamp(month), "amount_minor": amounts.get(month, 0)}
        for month in iter_months(start, end)
    ]
    return {"pending": _pending(pending), "points": points}


def _kind(rows: Sequence[Spend], month: date, kind: str) -> int:
    """Sum one kind in one month.

    Returns:
        The signed total.
    """
    return sum(row.amount_minor for row in rows if row.month == month and row.kind == kind)


def _categories(facts: Dash) -> list[dict[str, object]]:
    """Current spending beside the average of the twelve months before it.

    Returns:
        One item per category that has a figure.
    """
    opening = shift_month(facts.month, -_WINDOW)
    codes = {row.code for row in facts.rows if row.kind == "expense"}
    items: list[dict[str, object]] = []
    for code in sorted(codes):
        amount = -_kind(_only(facts.rows, code), facts.month, "expense")
        prior = _prior(facts.rows, code, opening, facts.month)
        if amount == 0 and prior == 0:
            continue
        items.append(_category(code, facts.labels, amount, prior // _WINDOW))
    return items


def _only(rows: Sequence[Spend], code: str) -> tuple[Spend, ...]:
    """Keep one category.

    Returns:
        The matching rows.
    """
    return tuple(row for row in rows if row.code == code)


def _prior(rows: Sequence[Spend], code: str, opening: date, month: date) -> int:
    """Sum positive spending in the months from `opening` up to `month`.

    Returns:
        The minor units.
    """
    total = 0
    for row in rows:
        if row.code == code and row.kind == "expense" and opening <= row.month < month:
            total -= row.amount_minor
    return total


def _category(
    code: str,
    labels: dict[str, dict[str, str]],
    amount: int,
    average: int,
) -> dict[str, object]:
    """One category bar.

    Returns:
        The code, its labels, the month, and the average.
    """
    return {
        "code": code,
        "label": labels.get(code, {}),
        "amount_minor": amount,
        "average_minor": average,
    }


def _months(facts: Dash) -> list[dict[str, object]]:
    """The twelve months ending at the dashboard month.

    Returns:
        Income and expense categories for each month.
    """
    opening = shift_month(facts.month, 1 - _WINDOW)
    built: list[dict[str, object]] = []
    for month in iter_months(opening, facts.month):
        built.append(_stack(facts.rows, month))
    return built


def _stack(rows: Sequence[Spend], month: date) -> dict[str, object]:
    """One month of the stacked trend.

    Returns:
        Income and the expense categories that are not zero.
    """
    codes = sorted({row.code for row in rows if row.kind == "expense" and row.month == month})
    categories = [
        {"code": code, "amount_minor": -_kind(_only(rows, code), month, "expense")}
        for code in codes
    ]
    return {
        "period": stamp(month),
        "income_minor": _kind(rows, month, "income"),
        "categories": [item for item in categories if item["amount_minor"]],
    }


def _years(rows: Sequence[Spend], labels: dict[str, dict[str, str]]) -> list[dict[str, object]]:
    """Group expense rows by year.

    Returns:
        The years, oldest first.
    """
    grouped: dict[int, dict[str, int]] = {}
    for row in rows:
        if row.kind != "expense":
            continue
        bucket = grouped.setdefault(row.month.year, {})
        bucket[row.code] = bucket.get(row.code, 0) - row.amount_minor
    return [_year(year, grouped[year], labels) for year in sorted(grouped)]


def _year(
    year: int,
    totals: dict[str, int],
    labels: dict[str, dict[str, str]],
) -> dict[str, object]:
    """One year of stacked expenses.

    Returns:
        The year, the total, and each category.
    """
    categories = [
        {"code": code, "label": labels.get(code, {}), "amount_minor": totals[code]}
        for code in sorted(totals)
        if totals[code]
    ]
    return {"year": year, "total_minor": sum(totals.values()), "categories": categories}


def _pending(figure: tuple[int, int]) -> dict[str, int]:
    """The pending count and total.

    Returns:
        The figure.
    """
    return {"count": figure[0], "total_minor": figure[1]}
