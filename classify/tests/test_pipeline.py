"""The pipeline on a synthetic batch. Nothing is registered."""

from decimal import Decimal

from moneta_classify.pipeline import classify_batch
from moneta_classify.pipeline_samples import mixed_batch
from moneta_classify.pipeline_types import PipelineProposal
from moneta_contracts.enums import ConfidenceBand


def test_a_withdrawal_beats_a_matching_rule() -> None:
    """The cash linker decides, and the matching rule only contributes its tag."""
    withdrawal = _found()["cash"]
    assert withdrawal.source == "linker"
    assert withdrawal.parts[0].category_code == "levantamento"
    assert withdrawal.parts[0].tags == ["viagem"]
    _expect_linker(withdrawal, "cash_withdrawal")


def test_a_rule_beats_history_for_the_same_merchant() -> None:
    """A classify rule is decisive even when the merchant has a repeated label."""
    rule = _found()["rule"]
    assert rule.source == "rule"
    assert rule.parts[0].category_code == "casa"
    assert rule.scope_confidence == Decimal("1.000")
    _expect_rule(rule)


def _found() -> dict[str, PipelineProposal]:
    """Run the mixed batch once."""
    return {item.line_id: item for item in classify_batch(mixed_batch(), explain=True)}


def _expect_linker(proposal: PipelineProposal, code: str) -> None:
    """The explanation names the linker and a high band."""
    assert proposal.explanation is not None
    assert proposal.explanation.linker == code
    assert proposal.explanation.band is ConfidenceBand.HIGH


def _expect_rule(proposal: PipelineProposal) -> None:
    """The explanation names the deciding rule."""
    assert proposal.explanation is not None
    assert proposal.explanation.rule is not None
    assert proposal.explanation.rule.rule_id == "regra_casa"
