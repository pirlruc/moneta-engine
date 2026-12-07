"""Threshold selection and a synthetic evaluation run."""

import json
import warnings
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import pytest

from moneta_classify.evaluate import (
    Judgement,
    evaluate_samples,
    metrics_document,
    months_before,
    resolve,
    select_threshold,
    time_split,
)
from moneta_classify.features import Sample, SampleLabel, SampleText
from moneta_classify.history_types import PastLine, PastPart
from moneta_classify.model import score_model, train_model
from moneta_contracts.enums import AllocationSource

_ZERO = Decimal("0")
_ONE = Decimal("1")


def _judgement(
    scope: str,
    label: str,
    scope_ok: bool,
    label_ok: bool,
) -> Judgement:
    """One scored validation line."""
    return Judgement(Decimal(scope), Decimal(label), scope_ok, label_ok)


def test_threshold_is_the_lowest_that_clears_both_heads() -> None:
    """0.85 is kept when it is already precise, and raised when it is not."""
    precise = tuple(_judgement("0.90", "0.90", True, True) for _ in range(10))
    assert select_threshold(precise) == Decimal("0.850")
    mixed = tuple(_judgement("0.99", "0.99", True, True) for _ in range(9)) + (
        _judgement("0.99", "0.899", True, False),
    )
    assert select_threshold(mixed) == Decimal("0.900")
    assert select_threshold(()) == Decimal("0.850")
    hopeless = tuple(_judgement("0.99", "0.99", False, False) for _ in range(10))
    assert select_threshold(hopeless) == Decimal("0.850")


def test_exact_target_is_accepted() -> None:
    """Precision of 0.97 at the floor is enough."""
    rows = tuple(_judgement("0.90", "0.90", True, True) for _ in range(97))
    rows += tuple(_judgement("0.90", "0.90", False, False) for _ in range(3))
    assert select_threshold(rows) == Decimal("0.850")


def test_months_and_the_time_split() -> None:
    """The cut is six months before the latest date. That day stays in validation."""
    assert months_before(date(2024, 8, 31), 6) == date(2024, 2, 29)
    assert months_before(date(2023, 3, 31), 1) == date(2023, 2, 28)
    train, valid = time_split((
        _row("LOJA CASA", "joint", "casa", date(2024, 6, 14)),
        _row("LOJA CASA", "joint", "casa", date(2024, 6, 15)),
        _row("LOJA CASA", "joint", "casa", date(2024, 12, 15)),
    ))
    assert [sample.value_date for sample in train] == [date(2024, 6, 14)]
    assert [sample.value_date for sample in valid] == [date(2024, 6, 15), date(2024, 12, 15)]


def test_fallback_names_the_account_default() -> None:
    """With no history and no model the proposal is varias at confidence zero."""
    sample = _row("LOJA NOVA", "joint", "casa", date(2024, 6, 1))
    proposal = resolve(sample, (), None, "joint")
    assert proposal.source == "fallback"
    assert proposal.default_scope is True
    assert proposal.scope_confidence == Decimal("0.000")
    assert proposal.parts[0].category_code == "varias"
    assert proposal.parts[0].scope_code == "joint"
    assert proposal.parts[0].source is AllocationSource.MODEL
    assert proposal.parts[0].amount_minor == sample.amount_minor


def test_model_scores_each_line_without_writing_a_file() -> None:
    """Repeated synthetic lines train and score in memory."""
    samples = _repeated()
    model = train_model(samples)
    scores = score_model(model, samples[:2])
    assert len(scores) == 2
    assert scores[0].scope.confidence >= _ZERO
    assert scores[0].label.top


def test_synthetic_run_reports_threshold_and_shares() -> None:
    """The holdout run validates, and history and the model each answer a line."""
    samples = _year()
    past = tuple(_past(sample) for sample in samples if sample.value_date < date(2024, 6, 15))
    metrics = evaluate_samples(samples, past, "joint")
    document = metrics_document(metrics)
    json.dumps(document)
    assert set(document) == {
        "scope_top1",
        "scope_top3",
        "label_top1",
        "label_top3",
        "label_macro_f1",
        "precision_scope",
        "precision_label",
        "coverage",
        "threshold",
        "share_history",
        "share_model",
        "share_fallback",
    }
    assert metrics.gate.threshold >= Decimal("0.850")
    for value in document.values():
        assert _ZERO <= Decimal(value) <= _ONE
    assert metrics.shares.history > _ZERO
    assert metrics.shares.model > _ZERO
    assert metrics.shares.fallback == Decimal("0.000")


def test_empty_split_is_refused() -> None:
    """A single month cannot be both the training set and the holdout."""
    sample = _row("LOJA CASA", "joint", "casa", date(2024, 6, 1))
    with pytest.raises(ValueError, match="time split"):
        evaluate_samples((sample,), (), "joint")


def test_history_wins_over_the_model() -> None:
    """A merchant with three confirmed lines is not sent to the model."""
    sample = _row("LOJA CASA", "joint", "casa", date(2024, 8, 1))
    past = tuple(_past(sample) for _ in range(3))
    model = train_model(_repeated())
    proposal = resolve(sample, past, model, "personal")
    assert proposal.source == "history"
    assert proposal.parts[0].category_code == "casa"
    assert sum(part.amount_minor for part in proposal.parts) == sample.amount_minor


def test_a_frequent_subcategory_is_proposed() -> None:
    """The model keeps a subcategory that the training lines repeat."""
    trained = tuple(
        _row("LOJA CASA", "joint", "casa", date(2024, 1, 15), _Pick(subcategory="imi"))
        for _ in range(5)
    )
    trained += tuple(_row("LOJA COMIDA", "personal", "comida", date(2024, 1, 15)) for _ in range(5))
    model = train_model(trained)
    sample = _row(
        "LOJA NOVA",
        "joint",
        "casa",
        date(2024, 8, 1),
        _Pick(text="COMPRA LOJA CASA TESTE"),
    )
    proposal = resolve(sample, (), model, "personal")
    assert proposal.source == "model"
    assert proposal.parts[0].subcategory_code == "imi"
    assert proposal.default_scope is False


def test_holdout_mistakes_still_produce_metrics() -> None:
    """A wrong holdout label and an unseen category exercise both F1 arms."""
    rows: list[Sample] = []
    for month in range(1, 6):
        when = date(2024, month, 10)
        rows.extend(_row("LOJA CASA", "joint", "casa", when) for _ in range(3))
        rows.extend(_row("LOJA COMIDA", "personal", "comida", when) for _ in range(3))
    later = date(2024, 8, 10)
    rows.append(_row("LOJA CASA", "joint", "casa", later))
    rows.append(_row("LOJA COMIDA", "personal", "comida", later))
    rows.append(
        _row("LOJA COMIDA", "personal", "comida", later, _Pick(text="COMPRA LOJA CASA TESTE"))
    )
    rows.append(
        _row("LOJA VIAGEM", "joint", "viagem", later, _Pick(text="COMPRA LOJA VIAGEM TESTE"))
    )
    metrics = evaluate_samples(tuple(rows), (), "joint")
    assert metrics.accuracy.label_macro_f1 >= Decimal("0.000")
    assert metrics.gate.threshold >= Decimal("0.850")


def test_unseparated_lines_report_zero_precision() -> None:
    """Identical text cannot clear 0.85, so precision at the floor is zero."""
    rows: list[Sample] = []
    for month, category, scope in (
        (1, "casa", "joint"),
        (1, "comida", "personal"),
        (12, "casa", "joint"),
        (12, "comida", "personal"),
    ):
        when = date(2024, month, 15)
        rows.extend(
            _row(
                "LOJA TESTE",
                scope,
                category,
                when,
                _Pick(text="COMPRA LOJA TESTE", amount=-1000),
            )
            for _ in range(4)
        )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        metrics = evaluate_samples(tuple(rows), (), "joint")
    assert metrics.gate.precision_scope == Decimal("0.000")
    assert metrics.gate.precision_label == Decimal("0.000")
    assert metrics.gate.coverage == Decimal("0.000")


@dataclass(frozen=True)
class _Pick:
    """Optional overrides for one synthetic line."""

    subcategory: str | None = None
    text: str | None = None
    amount: int | None = None


def _row(
    merchant: str,
    scope: str,
    category: str,
    when: date,
    pick: _Pick | None = None,
) -> Sample:
    """One synthetic allocation."""
    chosen = pick or _Pick()
    amount = chosen.amount
    if amount is None:
        amount = -1000 if category == "casa" else -2500
    text = chosen.text
    if text is None:
        text = "COMPRA LOJA CASA TESTE" if category == "casa" else "COMPRA LOJA COMIDA TESTE"
    return Sample(
        text=SampleText(text, merchant, "purchase", "acct_teste", "debit"),
        label=SampleLabel(scope, category, chosen.subcategory),
        amount_minor=amount,
        value_date=when,
        weight=Decimal("1"),
    )


def _past(sample: Sample) -> PastLine:
    """The confirmed line a sample would have come from."""
    part = PastPart(
        sample.label.scope_code,
        sample.label.category_code,
        None,
        sample.amount_minor,
    )
    return PastLine(sample.text.merchant_key, sample.text.sign, sample.value_date, (part,))


def _repeated() -> tuple[Sample, ...]:
    """Enough repeated rows for the character vectorizer."""
    casa = tuple(_row("LOJA CASA", "joint", "casa", date(2024, 1, 15)) for _ in range(4))
    comida = tuple(_row("LOJA COMIDA", "personal", "comida", date(2024, 1, 15)) for _ in range(4))
    return casa + comida


def _year() -> tuple[Sample, ...]:
    """Two merchants across a year, plus one unseen merchant in the holdout."""
    rows: list[Sample] = []
    for month in range(1, 13):
        when = date(2024, month, 15)
        for _ in range(3):
            rows.append(_row("LOJA CASA", "joint", "casa", when))
            rows.append(_row("LOJA COMIDA", "personal", "comida", when))
    rows.append(_row("LOJA NOVA", "joint", "casa", date(2024, 12, 15)))
    return tuple(rows)
