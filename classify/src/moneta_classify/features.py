"""Columns for the in-memory model. Money stays in minor units."""

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

_BINS = 12
_TOKEN_MIN = 3
_SUB_MIN = 5
_OTHER = "AMT_OTHER"


@dataclass(frozen=True)
class SampleText:
    """The text and codes a line contributes as features."""

    description: str
    merchant_key: str
    txn_type: str
    account_id: str
    sign: str


@dataclass(frozen=True)
class SampleLabel:
    """The confirmed scope and category of one allocation."""

    scope_code: str
    category_code: str
    subcategory_code: str | None


@dataclass(frozen=True)
class Sample:
    """One confirmed allocation. `weight` is the part's share of its line."""

    text: SampleText
    label: SampleLabel
    amount_minor: int
    value_date: date
    weight: Decimal


@dataclass(frozen=True)
class FeatureText:
    """Description and merchant text."""

    description: str
    merchant_key: str


@dataclass(frozen=True)
class FeatureCode:
    """One-hot columns, including the day and amount bins."""

    txn_type: str
    account_id: str
    sign: str
    day_bin: str
    amount_bin: str
    amount_token: str


@dataclass(frozen=True)
class FeatureRow:
    """Text and bins. The model fits the vectorizer."""

    text: FeatureText
    codes: FeatureCode


@dataclass(frozen=True)
class Prepared:
    """Training columns, bin edges, and the subcategories the label head keeps."""

    rows: tuple[FeatureRow, ...]
    scopes: tuple[str, ...]
    labels: tuple[str, ...]
    weights: tuple[float, ...]
    edges: tuple[float, ...]
    tokens: tuple[int, ...]
    frequent: frozenset[str]


def prepare(samples: Sequence[Sample]) -> Prepared:
    """Fit bins, amount tokens, and subcategory labels on these samples.

    Returns:
        Columns a model can train on.
    """
    edges = _edges([_log(sample.amount_minor) for sample in samples])
    tokens = _tokens(samples)
    frequent = _frequent(samples)
    rows = tuple(_row(sample, edges, tokens) for sample in samples)
    labels = tuple(
        label_for(sample.label.category_code, sample.label.subcategory_code, frequent)
        for sample in samples
    )
    return Prepared(
        rows=rows,
        scopes=tuple(sample.label.scope_code for sample in samples),
        labels=labels,
        weights=tuple(float(sample.weight) for sample in samples),
        edges=tuple(edges),
        tokens=tuple(sorted(tokens)),
        frequent=frequent,
    )


def project(samples: Sequence[Sample], fitted: Prepared) -> tuple[FeatureRow, ...]:
    """Apply a fitted preparation to further samples.

    Returns:
        One feature row per sample.
    """
    edges = list(fitted.edges)
    tokens = set(fitted.tokens)
    return tuple(_row(sample, edges, tokens) for sample in samples)


def label_for(category: str, subcategory: str | None, frequent: frozenset[str]) -> str:
    """Return `category|subcategory` when that subcategory has enough samples.

    Returns:
        `category|*` when the subcategory is missing or rare.
    """
    if subcategory is not None and subcategory in frequent:
        return f"{category}|{subcategory}"
    return f"{category}|*"


def day_bin(day: int) -> str:
    """Bin a day of the month into the four review bands.

    Returns:
        `d01`, `d06`, `d11`, or `d21`.
    """
    if day <= 5:
        return "d01"
    if day <= 10:
        return "d06"
    if day <= 20:
        return "d11"
    return "d21"


def _row(sample: Sample, edges: Sequence[float], tokens: set[int]) -> FeatureRow:
    """Build one feature row.

    Returns:
        Text, categories, and bins for the sample.
    """
    cents = abs(sample.amount_minor)
    return FeatureRow(
        text=FeatureText(sample.text.description, sample.text.merchant_key),
        codes=FeatureCode(
            txn_type=sample.text.txn_type,
            account_id=sample.text.account_id,
            sign=sample.text.sign,
            day_bin=day_bin(sample.value_date.day),
            amount_bin=_bin(_log(sample.amount_minor), edges),
            amount_token=f"AMT_{cents}" if cents in tokens else _OTHER,
        ),
    )


def _edges(values: list[float]) -> list[float]:
    """Twelve quantile edges. Duplicate edges collapse.

    Returns:
        A non-decreasing list of cut points.
    """
    if not values:
        return [0.0]
    ordered = sorted(values)
    edges = [_at(ordered, step) for step in range(_BINS + 1)]
    unique = [edges[0]]
    for edge in edges[1:]:
        if edge > unique[-1]:
            unique.append(edge)
    return unique


def _at(ordered: list[float], step: int) -> float:
    """Return the value at one quantile position.

    Returns:
        The sample at that index.
    """
    position = (len(ordered) - 1) * step // _BINS
    return ordered[position]


def _bin(value: float, edges: Sequence[float]) -> str:
    """Place a value into the right-open bins defined by `edges`.

    Returns:
        The bin index, as text.
    """
    index = 0
    for edge in edges[1:]:
        if value > edge:
            index += 1
    return str(index)


def _tokens(samples: Sequence[Sample]) -> set[int]:
    """Keep exact amounts that appear at least three times.

    Returns:
        The minor-unit amounts that earn an `AMT_<cents>` token.
    """
    counts = Counter(abs(sample.amount_minor) for sample in samples)
    return {cents for cents, count in counts.items() if count >= _TOKEN_MIN}


def _frequent(samples: Sequence[Sample]) -> frozenset[str]:
    """Keep subcategories with at least five samples.

    Returns:
        Those subcategory codes.
    """
    counts = Counter(
        sample.label.subcategory_code
        for sample in samples
        if sample.label.subcategory_code is not None
    )
    return frozenset(code for code, count in counts.items() if count >= _SUB_MIN)


def _log(minor: int) -> float:
    """Return `log1p(|amount| / 100)` for binning.

    Returns:
        The transformed magnitude. This is a feature, not an amount of money.
    """
    return math.log1p(abs(minor) / 100)
