"""Turn legacy details into subcategory and tag proposals. Nothing is stored."""

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from moneta_contracts.fold import fold_label
from moneta_contracts.legacy import LegacyWorkbook

_SPLIT = re.compile(r"^(.+?) - (.+)$")
_FREQUENT = 5
_TRIP = 3
_PREFIX = "Isolada - "


@dataclass(frozen=True)
class LabelPlan:
    """One legacy detail and the subcategory and tag it proposes."""

    category: str
    label: str
    subcategory: str
    tag: str | None
    kind: str


def scope_role(label: str) -> str | None:
    """Classify a legacy scope label.

    Returns:
        `joint`, `personal`, or None when the label is not a known scope.
    """
    if label == "Conjunta":
        return "joint"
    suffix = label.removeprefix(_PREFIX).strip()
    if label.startswith(_PREFIX) and suffix:
        return "personal"
    return None


def subcategory_code(name: str) -> str:
    """Return a subcategory code for a legacy detail.

    Returns:
        A lowercase code of at most 64 characters.
    """
    raw = "".join(ch if ch.isascii() and ch.isalnum() else "_" for ch in fold_label(name))
    compact = "_".join(part for part in raw.split("_") if part)
    if not compact or not compact[0].isalpha():
        compact = f"s{compact}"
    return compact[:64]


def plan_labels(pairs: Sequence[tuple[str, str]]) -> tuple[LabelPlan, ...]:
    """Propose one mapping per distinct detail.

    A detail used at least five times becomes a subcategory. A rarer detail
    becomes `Outros` plus a tag. `Place - Detail` becomes a trip tag and the
    detail subcategory when that detail is already frequent and the place
    occurs at least three times.

    Returns:
        The proposals, ordered by category and detail.
    """
    grouped: dict[str, list[str]] = {}
    for category, label in pairs:
        grouped.setdefault(category, []).append(label)
    planned: list[LabelPlan] = []
    for category in sorted(grouped):
        planned.extend(_category_plans(category, grouped[category]))
    return tuple(planned)


def category_names(book: LegacyWorkbook) -> tuple[str, ...]:
    """Return the legacy category names a workbook uses.

    Returns:
        The names, once each, in order.
    """
    names = [row.category for row in book.conta]
    names.extend(row.category for row in (*book.levantamento, *book.cartao) if row.category)
    return tuple(sorted(set(names)))


def detail_pairs(book: LegacyWorkbook) -> tuple[tuple[str, str], ...]:
    """Return category and detail pairs that have a detail.

    A withdrawal row without a category is a withdrawal.

    Returns:
        The pairs.
    """
    bank = tuple((row.category, row.detail) for row in book.conta if row.detail)
    spent = tuple(
        (row.category or "Despesas Levantamento", row.detail)
        for row in (*book.levantamento, *book.cartao)
        if row.detail
    )
    return bank + spent


def missing_categories(known: set[str], found: Sequence[str]) -> tuple[str, ...]:
    """Return category names that are not in the seeded taxonomy.

    Returns:
        The missing names, in order.
    """
    return tuple(sorted({name for name in found if name not in known}))


def scope_labels(book: LegacyWorkbook) -> tuple[str, ...]:
    """Return the scope labels named by the movement tables and the scope sheet.

    Returns:
        The labels, once each, in order.
    """
    labels = {row.scope for row in book.conta}
    labels.update(row.scope for row in (*book.levantamento, *book.cartao))
    labels.update(book.scopes)
    return tuple(sorted(labels))


def unknown_scopes(labels: Sequence[str]) -> tuple[str, ...]:
    """Return scope labels that are neither joint nor personal.

    Returns:
        The labels, in the order given.
    """
    return tuple(label for label in labels if scope_role(label) is None)


def held_back(dates: Sequence[date], cutoff: date | None) -> int:
    """Count rows strictly after the cutoff.

    Returns:
        Zero when there is no cutoff.
    """
    if cutoff is None:
        return 0
    return sum(1 for item in dates if item > cutoff)


def _category_plans(category: str, labels: Sequence[str]) -> tuple[LabelPlan, ...]:
    """Propose the mappings for one category.

    Returns:
        One proposal per distinct detail.
    """
    counts = Counter(labels)
    known = {label for label, count in counts.items() if count >= _FREQUENT}
    trips = _trips(labels)
    return tuple(_one(category, label, counts[label], known, trips) for label in sorted(counts))


def _trips(labels: Sequence[str]) -> dict[str, int]:
    """Count place prefixes in one category.

    Returns:
        How many details use each prefix.
    """
    found: dict[str, int] = {}
    for label in labels:
        match = _SPLIT.fullmatch(label)
        if match is None:
            continue
        left = match.group(1)
        found[left] = found.get(left, 0) + 1
    return found


def _one(
    category: str,
    label: str,
    count: int,
    known: set[str],
    trips: dict[str, int],
) -> LabelPlan:
    """Propose the mapping for one detail.

    Returns:
        The proposal.
    """
    match = _SPLIT.fullmatch(label)
    if match is not None and trips.get(match.group(1), 0) >= _TRIP and match.group(2) in known:
        return _plan(category, label, match.group(2), match.group(1), "trip")
    if count >= _FREQUENT:
        return _plan(category, label, label, None, "other")
    return _plan(category, label, "Outros", label, "other")


def _plan(category: str, label: str, subcategory: str, tag: str | None, kind: str) -> LabelPlan:
    """Build one proposal.

    Returns:
        The proposal.
    """
    return LabelPlan(category, label, subcategory, tag, kind)
