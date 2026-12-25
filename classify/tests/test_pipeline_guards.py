"""Refund cap, leave-one-out history, and unusable templates. Nothing is registered."""

from dataclasses import replace
from datetime import date

from moneta_classify.history_types import PastLine, PastPart
from moneta_classify.pipeline import classify_batch
from moneta_classify.pipeline_samples import TEMPLATE, batch, staged
from moneta_classify.pipeline_types import PipelineLine, PipelineProposal
from moneta_contracts.enums import ConfidenceBand, TxnType
from moneta_contracts.money import confidence_band
from moneta_contracts.templates import FixedPart, RemainderPart

_WHEN = date(2024, 1, 15)
_CASA = PastPart("joint", "casa", None, -1000)


def test_a_refund_without_a_purchase_stays_at_most_medium() -> None:
    """A rule may label it, and the numbers themselves stay under the threshold."""
    data = batch((_refund("back", "LOJA NOVA", "DEVOLUCAO LOJA REGRA"),), model=False)
    proposal = classify_batch(data, explain=True)[0]
    assert proposal.source == "rule"
    assert _band(proposal) is ConfidenceBand.MEDIUM
    assert proposal.explanation is not None
    assert proposal.explanation.band is ConfidenceBand.MEDIUM


def test_a_refund_without_a_purchase_reads_the_debit_history() -> None:
    """Purchases of the merchant label the refund, and the cap still applies."""
    data = batch((_refund("back", "LOJA TESTE", "DEVOLUCAO LOJA TESTE"),), model=False)
    past = tuple(PastLine("LOJA TESTE", "debit", _WHEN, (_CASA,)) for _ in range(12))
    proposal = classify_batch(replace(data, past=past))[0]
    assert proposal.source == "history"
    assert proposal.parts[0].amount_minor == 1000
    assert _band(proposal) is ConfidenceBand.MEDIUM


def test_a_scored_line_does_not_vote_for_itself() -> None:
    """Two other lines are not enough history."""
    past = tuple(PastLine("LOJA TESTE", "debit", _WHEN, (_CASA,), str(n)) for n in range(3))
    data = batch((staged("0", "LOJA TESTE", "COMPRA LOJA TESTE"),), model=False)
    assert classify_batch(replace(data, past=past))[0].source == "fallback"


def test_a_template_larger_than_the_line_falls_through() -> None:
    """One small line must not fail the whole file. The explanation says why."""
    line = staged("split", "LOJA DIVISAO", "COMPRA LOJA DIVISAO", TxnType.PURCHASE, -100)
    fixed = FixedPart(part="fixed", minor=500, scope_code="joint", category_code="casa")
    rest = RemainderPart(part="remainder", scope_code="joint", category_code="comida")
    data = batch((line,), model=False, include_split=True)
    data = replace(data, templates={str(TEMPLATE): (fixed, rest)})
    proposal = classify_batch(data, explain=True)[0]
    assert proposal.source == "fallback"
    assert proposal.explanation is not None
    assert proposal.explanation.rule is not None
    assert proposal.explanation.rule.notes == ("template_unusable",)


def _refund(line_id: str, merchant: str, description: str) -> PipelineLine:
    """A refund with no purchase in sight."""
    line = staged(line_id, merchant, description, TxnType.REFUND, 1000)
    return replace(line, sign="credit")


def _band(proposal: PipelineProposal) -> ConfidenceBand:
    """The band a caller computes from the two confidences."""
    return confidence_band(
        proposal.scope_confidence, proposal.label_confidence, batch((), model=False).threshold
    )
