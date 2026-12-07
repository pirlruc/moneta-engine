"""Time-split evaluation of the history step and the in-memory model."""

import calendar
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from moneta_classify.features import Sample, label_for
from moneta_classify.history import match_history
from moneta_classify.history_types import HistoryQuery, PastLine
from moneta_classify.model import MemoryModel, ModelScore, score_model, train_model
from moneta_contracts.api import AllocationDraft
from moneta_contracts.enums import AllocationSource

_HOLDOUT_MONTHS = 6
_HISTORY_MONTHS = 24
_FLOOR = Decimal("0.85")
_TARGET = Decimal("0.97")
_MILLI = Decimal("0.001")
_STEPS = range(850, 1001)


@dataclass(frozen=True)
class Judgement:
    """One validation line scored against its confirmed labels."""

    scope_confidence: Decimal
    label_confidence: Decimal
    scope_ok: bool
    label_ok: bool


@dataclass(frozen=True)
class Proposal:
    """What the history step, the model, or the fallback would show. Not a ledger row."""

    source: str
    scope_confidence: Decimal
    label_confidence: Decimal
    parts: tuple[AllocationDraft, ...]
    default_scope: bool


@dataclass(frozen=True)
class Accuracy:
    """Top-k accuracy and the label-head F1."""

    scope_top1: Decimal
    scope_top3: Decimal
    label_top1: Decimal
    label_top3: Decimal
    label_macro_f1: Decimal


@dataclass(frozen=True)
class Gate:
    """Precision and coverage at the chosen threshold."""

    precision_scope: Decimal
    precision_label: Decimal
    coverage: Decimal
    threshold: Decimal


@dataclass(frozen=True)
class Shares:
    """How many holdout lines each step answered."""

    history: Decimal
    model: Decimal
    fallback: Decimal


@dataclass(frozen=True)
class RunMetrics:
    """The numbers a model run stores. Real-data accuracy is checked separately."""

    accuracy: Accuracy
    gate: Gate
    shares: Shares


def months_before(day: date, count: int) -> date:
    """Return the calendar date `count` months before `day`.

    Returns:
        The same day of that month, or the last day when the month is shorter.
    """
    month = day.month - count
    year = day.year
    while month <= 0:
        month += 12
        year -= 1
    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last))


def time_split(samples: Sequence[Sample]) -> tuple[tuple[Sample, ...], tuple[Sample, ...]]:
    """Train on dates before the last six months and validate on the rest.

    Returns:
        The training samples and the validation samples.
    """
    latest = max(sample.value_date for sample in samples)
    cut = months_before(latest, _HOLDOUT_MONTHS)
    train = tuple(sample for sample in samples if sample.value_date < cut)
    valid = tuple(sample for sample in samples if sample.value_date >= cut)
    return train, valid


def select_threshold(rows: Sequence[Judgement]) -> Decimal:
    """Pick the lowest threshold at or above 0.85 whose precision is at least 0.97.

    Both heads have to clear the target. When none does, the floor stands.

    Returns:
        The threshold.
    """
    for step in _STEPS:
        threshold = Decimal(step) / Decimal(1000)
        if _both(rows, threshold):
            return threshold
    return _FLOOR


def resolve(
    sample: Sample,
    past: Sequence[PastLine],
    model: MemoryModel | None,
    default_scope: str,
) -> Proposal:
    """History first, then the model, then the account default.

    Returns:
        A proposal. It does not register the line.
    """
    hit = match_history(_query(sample), past)
    if hit is not None:
        return Proposal("history", hit.confidence, hit.confidence, hit.parts, False)
    if model is None:
        return _fallback(sample, default_scope)
    score = score_model(model, (sample,))[0]
    return _from_model(sample, score)


def evaluate_samples(
    samples: Sequence[Sample],
    past: Sequence[PastLine],
    default_scope: str,
) -> RunMetrics:
    """Fit on the earlier lines, score the holdout, and record which step answered.

    Returns:
        Metrics for this run.

    Raises:
        ValueError: The holdout left one of the two sides empty.
    """
    train, valid = time_split(samples)
    if not train or not valid:
        raise ValueError("the time split needs training and validation lines")
    model = train_model(train)
    scores = score_model(model, valid)
    threshold = select_threshold(_judgements(valid, scores, model))
    return _metrics(valid, scores, model, threshold, _shares(valid, past, model, default_scope))


def metrics_document(metrics: RunMetrics) -> dict[str, str]:
    """Render metrics as decimal strings a caller can store as JSON.

    Returns:
        One string per field.
    """
    return {
        "scope_top1": str(metrics.accuracy.scope_top1),
        "scope_top3": str(metrics.accuracy.scope_top3),
        "label_top1": str(metrics.accuracy.label_top1),
        "label_top3": str(metrics.accuracy.label_top3),
        "label_macro_f1": str(metrics.accuracy.label_macro_f1),
        "precision_scope": str(metrics.gate.precision_scope),
        "precision_label": str(metrics.gate.precision_label),
        "coverage": str(metrics.gate.coverage),
        "threshold": str(metrics.gate.threshold),
        "share_history": str(metrics.shares.history),
        "share_model": str(metrics.shares.model),
        "share_fallback": str(metrics.shares.fallback),
    }


def _query(sample: Sample) -> HistoryQuery:
    """Build the history query for one sample.

    Returns:
        The merchant, sign, amount, and the start of the 24-month window.
    """
    return HistoryQuery(
        merchant_key=sample.text.merchant_key,
        sign=sample.text.sign,
        amount_minor=sample.amount_minor,
        since=months_before(sample.value_date, _HISTORY_MONTHS),
    )


def _fallback(sample: Sample, default_scope: str) -> Proposal:
    """Propose category `varias` and the account's default scope.

    Returns:
        A zero-confidence proposal marked as the account default.
    """
    part = AllocationDraft(
        scope_code=default_scope,
        category_code="varias",
        amount_minor=sample.amount_minor,
        source=AllocationSource.MODEL,
    )
    return Proposal("fallback", Decimal("0.000"), Decimal("0.000"), (part,), True)


def _from_model(sample: Sample, score: ModelScore) -> Proposal:
    """Turn the leading classes into one allocation.

    Returns:
        A model proposal for the whole amount.
    """
    category, subcategory = _codes(score.label.top[0])
    part = AllocationDraft(
        scope_code=score.scope.top[0],
        category_code=category,
        subcategory_code=subcategory,
        amount_minor=sample.amount_minor,
        source=AllocationSource.MODEL,
    )
    return Proposal("model", score.scope.confidence, score.label.confidence, (part,), False)


def _codes(label: str) -> tuple[str, str | None]:
    """Split a `category|subcategory` label.

    Returns:
        The category, and the subcategory when it is not the catch-all.
    """
    category, _, subcategory = label.partition("|")
    if subcategory in ("", "*"):
        return category, None
    return category, subcategory


def _judgements(
    samples: Sequence[Sample],
    scores: Sequence[ModelScore],
    model: MemoryModel,
) -> tuple[Judgement, ...]:
    """Compare each score with the label the training set would have used.

    Returns:
        One judgement per validation line.
    """
    frequent = model.prepared.frequent
    rows: list[Judgement] = []
    for sample, score in zip(samples, scores, strict=True):
        expected = label_for(sample.label.category_code, sample.label.subcategory_code, frequent)
        rows.append(
            Judgement(
                scope_confidence=score.scope.confidence,
                label_confidence=score.label.confidence,
                scope_ok=score.scope.top[0] == sample.label.scope_code,
                label_ok=score.label.top[0] == expected,
            )
        )
    return tuple(rows)


def _both(rows: Sequence[Judgement], threshold: Decimal) -> bool:
    """Require both heads to reach the precision target at `threshold`.

    Returns:
        True when both precisions are defined and high enough.
    """
    scope = _precision([(row.scope_confidence, row.scope_ok) for row in rows], threshold)
    label = _precision([(row.label_confidence, row.label_ok) for row in rows], threshold)
    return scope is not None and label is not None and scope >= _TARGET and label >= _TARGET


def _precision(pairs: Sequence[tuple[Decimal, bool]], threshold: Decimal) -> Decimal | None:
    """Precision among scores that clear `threshold`.

    Returns:
        The ratio, or nothing when no score clears it.
    """
    chosen = [ok for confidence, ok in pairs if confidence >= threshold]
    if not chosen:
        return None
    hits = sum(1 for ok in chosen if ok)
    return Decimal(hits) / Decimal(len(chosen))


def _shares(
    samples: Sequence[Sample],
    past: Sequence[PastLine],
    model: MemoryModel,
    default_scope: str,
) -> tuple[Decimal, Decimal, Decimal]:
    """Count how many holdout lines each step answered.

    Returns:
        History, model, and fallback shares.
    """
    counts: Counter[str] = Counter()
    for sample in samples:
        counts[resolve(sample, past, model, default_scope).source] += 1
    total = len(samples)
    return (
        _shown(_ratio(counts["history"], total)),
        _shown(_ratio(counts["model"], total)),
        _shown(_ratio(counts["fallback"], total)),
    )


def _metrics(
    samples: Sequence[Sample],
    scores: Sequence[ModelScore],
    model: MemoryModel,
    threshold: Decimal,
    shares: tuple[Decimal, Decimal, Decimal],
) -> RunMetrics:
    """Assemble the stored metrics.

    Returns:
        The run metrics.
    """
    frequent = model.prepared.frequent
    scope_truth = [sample.label.scope_code for sample in samples]
    label_truth = [
        label_for(sample.label.category_code, sample.label.subcategory_code, frequent)
        for sample in samples
    ]
    scope_ranked = [score.scope.top for score in scores]
    label_ranked = [score.label.top for score in scores]
    judgements = _judgements(samples, scores, model)
    return RunMetrics(
        accuracy=Accuracy(
            scope_top1=_accuracy(scope_truth, scope_ranked, 1),
            scope_top3=_accuracy(scope_truth, scope_ranked, 3),
            label_top1=_accuracy(label_truth, label_ranked, 1),
            label_top3=_accuracy(label_truth, label_ranked, 3),
            label_macro_f1=_macro_f1(label_truth, [row[0] for row in label_ranked]),
        ),
        gate=Gate(
            precision_scope=_at(judgements, threshold, scope=True),
            precision_label=_at(judgements, threshold, scope=False),
            coverage=_coverage(judgements, threshold),
            threshold=threshold,
        ),
        shares=Shares(history=shares[0], model=shares[1], fallback=shares[2]),
    )


def _accuracy(truth: Sequence[str], ranked: Sequence[tuple[str, ...]], depth: int) -> Decimal:
    """Top-k accuracy.

    Returns:
        The share of truths that appear in the first `depth` predictions.
    """
    hits = sum(1 for label, row in zip(truth, ranked, strict=True) if label in row[:depth])
    return _shown(_ratio(hits, len(truth)))


def _macro_f1(truth: Sequence[str], predicted: Sequence[str]) -> Decimal:
    """Unweighted mean F1 of the labels that appear in the truth.

    Returns:
        The mean, to the thousandth.
    """
    labels = sorted(set(truth))
    scores = [_f1(truth, predicted, label) for label in labels]
    return _shown(sum(scores, start=Decimal(0)) / Decimal(len(scores)))


def _f1(truth: Sequence[str], predicted: Sequence[str], label: str) -> Decimal:
    """F1 of one label.

    Returns:
        Zero when the label was never predicted correctly.
    """
    tp = fp = fn = 0
    for left, right in zip(truth, predicted, strict=True):
        if right == label and left == label:
            tp += 1
        elif right == label:
            fp += 1
        elif left == label:
            fn += 1
    if tp == 0:
        return Decimal(0)
    precision = Decimal(tp) / Decimal(tp + fp)
    recall = Decimal(tp) / Decimal(tp + fn)
    return Decimal(2) * precision * recall / (precision + recall)


def _at(rows: Sequence[Judgement], threshold: Decimal, *, scope: bool) -> Decimal:
    """Precision of one head at the chosen threshold.

    Returns:
        Zero when the head made no prediction at that threshold.
    """
    pairs = [
        (row.scope_confidence, row.scope_ok) if scope else (row.label_confidence, row.label_ok)
        for row in rows
    ]
    value = _precision(pairs, threshold)
    if value is None:
        return Decimal("0.000")
    return _shown(value)


def _coverage(rows: Sequence[Judgement], threshold: Decimal) -> Decimal:
    """Share of lines whose scope and label both clear the threshold.

    Returns:
        The coverage.
    """
    hits = sum(
        1 for row in rows if row.scope_confidence >= threshold and row.label_confidence >= threshold
    )
    return _shown(_ratio(hits, len(rows)))


def _ratio(hits: int, total: int) -> Decimal:
    """Return `hits / total`.

    Returns:
        The ratio.
    """
    return Decimal(hits) / Decimal(total)


def _shown(value: Decimal) -> Decimal:
    """Round a rate to the thousandth.

    Returns:
        The quantized rate.
    """
    return value.quantize(_MILLI)
