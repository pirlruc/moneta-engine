"""Linker and subcategory steps of the pipeline. Nothing is registered."""

from decimal import Decimal

from moneta_classify.link_model import ParentPart
from moneta_classify.pipeline import classify_batch
from moneta_classify.pipeline_samples import foreign, plain, staged, statement
from moneta_classify.pipeline_types import LinkContext, PipelineLine, PipelineProposal
from moneta_contracts.enums import TxnType


def test_a_card_debit_uses_the_settlement_category() -> None:
    """A matching statement makes the debit a card settlement."""
    debit = staged("pay", "CARD TESTE", "DD CARD TESTE", TxnType.DIRECT_DEBIT, -5000)
    proposal = _one((debit,), LinkContext((statement(),), frozenset({"CARD TESTE"}), {}))
    assert proposal.source == "linker"
    assert proposal.parts[0].category_code == "cartao_credito"
    _expect(proposal, "card_settlement")


def test_a_refund_inherits_the_purchase_split() -> None:
    """The refund copies the parent parts and does not register either line."""
    purchase = staged("buy", "LOJA TESTE", "COMPRA LOJA TESTE", TxnType.PURCHASE, -5000)
    refund = staged("back", "LOJA TESTE", "DEVOLUCAO LOJA TESTE", TxnType.REFUND, 2000)
    parent = ParentPart("joint", "casa", -5000, Decimal("0.910"))
    found = _many(
        (purchase, refund), LinkContext((), frozenset({"CARD TESTE"}), {"buy": (parent,)})
    )
    assert found["back"].source == "linker"
    assert found["back"].parts[0].category_code == "casa"
    assert found["back"].parts[0].amount_minor == 2000
    _expect(found["back"], "refund")


def test_a_conversion_fee_inherits_the_purchase() -> None:
    """The fee line is the linker decision. The purchase itself is not."""
    purchase = foreign("buy", "LOJA TESTE", "COMPRA LOJA TESTE", -10000)
    fee = staged("fee", "", "TAXA DE CONVERSAO", TxnType.FX_FEE, -100)
    parent = ParentPart("joint", "casa", -10000, Decimal("0.910"))
    found = _many((purchase, fee), LinkContext((), frozenset({"CARD TESTE"}), {"buy": (parent,)}))
    assert found["fee"].source == "linker"
    assert found["fee"].parts[0].amount_minor == -100
    assert found["buy"].source == "fallback"


def test_a_frequent_subcategory_is_kept() -> None:
    """Head B's category|subcategory label is split back into the two codes."""
    line = staged("imi", "LOJA IMI", "COMPRA LOJA IMI TESTE")
    data = plain((line,), LinkContext((), frozenset({"CARD TESTE"}), {}), model=True)
    proposal = classify_batch(data, explain=True)[0]
    assert proposal.source == "model"
    assert proposal.parts[0].category_code == "casa"
    assert proposal.parts[0].subcategory_code == "imi"


def _one(lines: tuple[PipelineLine, ...], context: LinkContext) -> PipelineProposal:
    """Classify the first line."""
    return classify_batch(plain(lines, context), explain=True)[0]


def _many(lines: tuple[PipelineLine, ...], context: LinkContext) -> dict[str, PipelineProposal]:
    """Classify without a model or rules."""
    rows = classify_batch(plain(lines, context), explain=True)
    return {item.line_id: item for item in rows}


def _expect(proposal: PipelineProposal, code: str) -> None:
    """The explanation names the linker."""
    assert proposal.explanation is not None
    assert proposal.explanation.linker == code
