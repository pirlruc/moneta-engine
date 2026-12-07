"""A synthetic holdout run of history and the in-memory model."""

import json
import warnings
from datetime import date
from decimal import Decimal

import pytest

from moneta_classify.evaluate import RunMetrics, evaluate_samples, metrics_document
from moneta_classify.features import Sample
from moneta_classify.model_samples import SampleChoice, past_line, sample_line, year_samples

_ZERO = Decimal("0")
_ONE = Decimal("1")
_FIELDS = frozenset({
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
})


def test_synthetic_run_reports_threshold_and_shares() -> None:
    """The holdout run validates, and history and the model each answer a line."""
    samples = year_samples()
    past = tuple(past_line(sample) for sample in samples if sample.value_date < date(2024, 6, 15))
    metrics = evaluate_samples(samples, past, "joint")
    document = metrics_document(metrics)
    _expect_document(document)
    _expect_shares(metrics)


def test_empty_split_is_refused() -> None:
    """A single month cannot be both the training set and the holdout."""
    sample = sample_line("LOJA CASA", "joint", "casa", date(2024, 6, 1))
    with pytest.raises(ValueError, match="time split"):
        evaluate_samples((sample,), (), "joint")


def test_holdout_mistakes_still_produce_metrics() -> None:
    """A wrong holdout label and an unseen category exercise both F1 arms."""
    metrics = evaluate_samples(tuple(_mistakes()), (), "joint")
    assert metrics.accuracy.label_macro_f1 >= _ZERO
    assert metrics.gate.threshold >= Decimal("0.850")


def test_unseparated_lines_report_zero_precision() -> None:
    """Identical text cannot clear 0.85, so precision at the floor is zero."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        metrics = evaluate_samples(tuple(_flat()), (), "joint")
    assert metrics.gate.precision_scope == _ZERO
    assert metrics.gate.precision_label == _ZERO
    assert metrics.gate.coverage == _ZERO


def _expect_document(document: dict[str, str]) -> None:
    """The stored document is JSON and every rate is between 0 and 1."""
    json.dumps(document)
    assert set(document) == _FIELDS
    for value in document.values():
        assert _ZERO <= Decimal(value) <= _ONE


def _expect_shares(metrics: RunMetrics) -> None:
    """History and the model each answer a holdout line. The floor holds."""
    assert metrics.gate.threshold >= Decimal("0.850")
    assert metrics.shares.history > _ZERO
    assert metrics.shares.model > _ZERO
    assert metrics.shares.fallback == _ZERO


def _mistakes() -> list[Sample]:
    """Separable training lines plus two holdout lines the model should miss."""
    rows: list[Sample] = []
    for month in range(1, 6):
        when = date(2024, month, 10)
        rows.extend(sample_line("LOJA CASA", "joint", "casa", when) for _ in range(3))
        rows.extend(sample_line("LOJA COMIDA", "personal", "comida", when) for _ in range(3))
    later = date(2024, 8, 10)
    rows.append(sample_line("LOJA CASA", "joint", "casa", later))
    rows.append(sample_line("LOJA COMIDA", "personal", "comida", later))
    rows.append(
        sample_line(
            "LOJA COMIDA",
            "personal",
            "comida",
            later,
            SampleChoice(text="COMPRA LOJA CASA TESTE"),
        )
    )
    rows.append(
        sample_line(
            "LOJA VIAGEM",
            "joint",
            "viagem",
            later,
            SampleChoice(text="COMPRA LOJA VIAGEM TESTE"),
        )
    )
    return rows


def _flat() -> list[Sample]:
    """Identical text and amount, with two labels, across the time split."""
    rows: list[Sample] = []
    choice = SampleChoice(text="COMPRA LOJA TESTE", amount=-1000)
    for month, category, scope in (
        (1, "casa", "joint"),
        (1, "comida", "personal"),
        (12, "casa", "joint"),
        (12, "comida", "personal"),
    ):
        when = date(2024, month, 15)
        rows.extend(sample_line("LOJA TESTE", scope, category, when, choice) for _ in range(4))
    return rows
