"""Fallback and split steps of the pipeline. Nothing is registered."""

from moneta_classify.pipeline import classify_batch
from moneta_classify.pipeline_samples import batch, staged
from moneta_classify.pipeline_types import PipelineProposal
from moneta_contracts.enums import ConfidenceBand, TxnType


def test_a_missing_model_falls_back_to_the_account_default() -> None:
    """Category varias is marked as the account default and does not confirm the line."""
    line = staged("empty", "LOJA VAZIA", "COMPRA LOJA VAZIA")
    data = batch((line,), model=False)
    proposal = classify_batch(data, explain=True)[0]
    assert proposal.source == "fallback"
    assert proposal.parts[0].category_code == "varias"
    _expect_low(proposal)
    assert classify_batch(data)[0].explanation is None


def test_a_split_rule_uses_the_template() -> None:
    """A supplied template divides the line. A missing one does not decide."""
    line = staged("split", "LOJA DIVISAO", "COMPRA LOJA DIVISAO", TxnType.PURCHASE, -10_000)
    divided = classify_batch(batch((line,), model=False, include_split=True))[0]
    assert divided.source == "rule"
    assert [part.amount_minor for part in divided.parts] == [-6000, -4000]
    skipped = classify_batch(batch((line,), model=False, include_split=True, with_template=False))
    assert skipped[0].source == "fallback"


def _expect_low(proposal: PipelineProposal) -> None:
    """The fallback explanation uses the account default."""
    assert proposal.explanation is not None
    assert proposal.explanation.default_scope is True
    assert proposal.explanation.band is ConfidenceBand.LOW
