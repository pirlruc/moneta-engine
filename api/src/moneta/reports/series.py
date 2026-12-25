"""Every monthly figure the old sheets could show, recomputed from the movement tables.

A series has a short name and no cell text. Members are numbered in the order of
their labels, and a category outside the standard list is `other1`, `other2`.
"""

from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date

from moneta.migration.curate import scope_role
from moneta.reports.columns import month_of
from moneta.reports.kinds import classify
from moneta_contracts.legacy import LegacyWorkbook

Series = dict[date, int]
_HEALTH = "saude"
_WITHDRAWAL = "Despesas Levantamento"


@dataclass(frozen=True)
class Fact:
    """One movement: its month, scope, kind, category code, and signed amount."""

    month: date
    scope: str
    kind: str
    code: str
    amount_minor: int


def facts_of(book: LegacyWorkbook) -> tuple[Fact, ...]:
    """Read every movement. Spending is positive in the cash and card sheets.

    Returns:
        The facts. Settlement and withdrawal rows are not spending and are left out.
    """
    others = _others(book)
    raw = [(row.value_date, row.scope, row.category, row.amount_minor) for row in book.conta]
    raw.extend(
        (row.value_date, row.scope, row.category or _WITHDRAWAL, -row.amount_minor)
        for row in (*book.levantamento, *book.cartao)
    )
    found: list[Fact] = []
    for day, scope, category, amount in raw:
        kind = classify(category)
        if kind is not None:
            code = others.get(category, kind.code)
            found.append(Fact(month_of(day), scope, kind.kind, code, amount))
    return tuple(found)


def all_series(facts: Sequence[Fact]) -> dict[str, Series]:
    """Build the joint columns and each member's columns.

    Returns:
        The series by name, joint ones first.
    """
    joint = _spending(facts, "joint")
    totals = _totals(joint)
    found = {f"joint.{code}": series for code, series in joint.items()}
    found.update({f"joint.{name}": series for name, series in totals.items()})
    labels = sorted({fact.scope for fact in facts if scope_role(fact.scope) == "personal"})
    for index, label in enumerate(labels, start=1):
        for name, series in _member(facts, label, totals):
            found[f"m{index}.{name}"] = series
    return found


def _others(book: LegacyWorkbook) -> dict[str, str]:
    """Number the spending categories outside the standard list.

    Returns:
        The code by category name.
    """
    names = {row.category for row in book.conta}
    names.update(row.category for row in (*book.levantamento, *book.cartao) if row.category)
    extra = sorted(name for name in names if _extra(name))
    return {name: f"other{index}" for index, name in enumerate(extra, start=1)}


def _extra(name: str) -> bool:
    """Return whether this is a spending category outside the standard list.

    Returns:
        True for such a name.
    """
    kind = classify(name)
    return kind is not None and kind.code == "extra"


def _spending(facts: Sequence[Fact], scope: str) -> dict[str, Series]:
    """Return the positive spending of one scope by category.

    Returns:
        One series per category.
    """
    found: dict[str, Series] = defaultdict(lambda: defaultdict(int))
    for fact in facts:
        owned = fact.scope == "Conjunta" if scope == "joint" else fact.scope == scope
        if owned and fact.kind == "expense":
            found[fact.code][fact.month] -= fact.amount_minor
    return dict(sorted(found.items()))


def _totals(joint: dict[str, Series]) -> dict[str, Series]:
    """Return the joint totals: all, the old one without health, and without each other.

    Returns:
        The totals by name.
    """
    old = [code for code in joint if code != _HEALTH]
    chosen = {"total": old, "total_all": list(joint), **_without(old)}
    return {name: _sum(joint[code] for code in codes) for name, codes in chosen.items()}


def _without(codes: Sequence[str]) -> dict[str, list[str]]:
    """Return the totals that leave out one category outside the standard list.

    Returns:
        The codes of each total.
    """
    return {
        f"total_without_{code}": [item for item in codes if item != code]
        for code in codes
        if code.startswith("other")
    }


def _member(
    facts: Sequence[Fact], label: str, totals: dict[str, Series]
) -> Iterator[tuple[str, Series]]:
    """Yield the columns of one adult.

    Yields:
        A name and its series.
    """
    income = _kind(facts, label, "income")
    transfer = _kind(facts, label, "transfer")
    received = _sum((income, transfer))
    spending = _spending(facts, label)
    own = _sum(tuple(spending.values()))
    contribution = _sum((received, _scaled(own, -1)))
    yield "received", received
    yield "income", income
    yield "transfer", transfer
    yield "investment", _kind(facts, label, "investment")
    yield "spending", own
    yield from ((f"spending.{code}", series) for code, series in spending.items())
    yield "contribution", contribution
    for name, total in totals.items():
        share = _halved(total)
        expenses = _sum((own, share))
        yield f"share.{name}", share
        yield f"expenses.{name}", expenses
        yield f"difference.{name}", _sum((received, _scaled(expenses, -1)))
        yield f"balance.{name}", _sum((contribution, _scaled(share, -1)))
    yield from _old_totals(spending, received, totals)


def _old_totals(
    spending: dict[str, Series], received: Series, totals: dict[str, Series]
) -> Iterator[tuple[str, Series]]:
    """Yield the totals of one adult as the old sheet adds them.

    That sheet has no column for health or for a child, so neither is in its total.

    Yields:
        A name and its series.
    """
    own = _sum(
        series
        for code, series in spending.items()
        if code != _HEALTH and not code.startswith("other")
    )
    for name, total in totals.items():
        expenses = _sum((own, _halved(total)))
        yield f"expenses_old.{name}", expenses
        yield f"difference_old.{name}", _sum((received, _scaled(expenses, -1)))


def _kind(facts: Sequence[Fact], label: str, kind: str) -> Series:
    """Return the signed sum of one kind for one scope.

    Returns:
        The series.
    """
    found: Series = defaultdict(int)
    for fact in facts:
        if fact.scope == label and fact.kind == kind:
            found[fact.month] += fact.amount_minor
    return found


def _sum(parts: Iterable[Series]) -> Series:
    """Add series month by month.

    Returns:
        The sum.
    """
    found: Series = defaultdict(int)
    for part in parts:
        for month, amount in part.items():
            found[month] += amount
    return found


def _scaled(series: Series, factor: int) -> Series:
    """Multiply a series.

    Returns:
        The new series.
    """
    return {month: amount * factor for month, amount in series.items()}


def _halved(series: Series) -> Series:
    """Return half of each month, rounded down to the cent.

    Returns:
        The new series.
    """
    return {month: amount // 2 for month, amount in series.items()}
