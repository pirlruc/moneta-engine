"""Resolving one line. History wins, then the model, then the account default."""

from datetime import date
from decimal import Decimal

from moneta_classify.evaluate import resolve
from moneta_classify.model import score_model, train_model
from moneta_classify.model_samples import SampleChoice, past_line, repeated_samples, sample_line
from moneta_contracts.enums import AllocationSource


def test_fallback_names_the_account_default() -> None:
    """With no history and no model the proposal is varias at confidence zero."""
    sample = sample_line("LOJA NOVA", "joint", "casa", date(2024, 6, 1))
    proposal = resolve(sample, (), None, "joint")
    assert proposal.source == "fallback"
    assert proposal.default_scope is True
    assert proposal.scope_confidence == Decimal("0.000")
    assert proposal.parts[0].category_code == "varias"
    assert proposal.parts[0].scope_code == "joint"
    assert proposal.parts[0].amount_minor == sample.amount_minor


def test_model_scores_each_line_without_writing_a_file() -> None:
    """Repeated synthetic lines train and score in memory."""
    samples = repeated_samples()
    model = train_model(samples)
    scores = score_model(model, samples[:2])
    assert len(scores) == 2
    assert scores[0].scope.confidence >= Decimal("0")
    assert scores[0].label.top


def test_history_wins_over_the_model() -> None:
    """A merchant with three confirmed lines is not sent to the model."""
    sample = sample_line("LOJA CASA", "joint", "casa", date(2024, 8, 1))
    past = tuple(past_line(sample) for _ in range(3))
    proposal = resolve(sample, past, train_model(repeated_samples()), "personal")
    assert proposal.source == "history"
    assert proposal.parts[0].category_code == "casa"
    assert sum(part.amount_minor for part in proposal.parts) == sample.amount_minor


def test_a_frequent_subcategory_is_proposed() -> None:
    """The model keeps a subcategory that the training lines repeat."""
    when = date(2024, 1, 15)
    choice = SampleChoice(subcategory="imi")
    trained = tuple(sample_line("LOJA CASA", "joint", "casa", when, choice) for _ in range(5))
    trained += tuple(sample_line("LOJA COMIDA", "personal", "comida", when) for _ in range(5))
    sample = sample_line(
        "LOJA NOVA",
        "joint",
        "casa",
        date(2024, 8, 1),
        SampleChoice(text="COMPRA LOJA CASA TESTE"),
    )
    proposal = resolve(sample, (), train_model(trained), "personal")
    assert proposal.source == "model"
    assert proposal.parts[0].subcategory_code == "imi"
    assert proposal.default_scope is False
    assert proposal.parts[0].source is AllocationSource.MODEL
