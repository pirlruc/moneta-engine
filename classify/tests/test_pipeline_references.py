"""Candidates from the ledger, and the link a proposal names. Nothing is registered."""

from dataclasses import replace
from datetime import date
from decimal import Decimal

from moneta_classify.link_model import ParentPart, StatementView
from moneta_classify.pipeline import classify_batch
from moneta_classify.pipeline_samples import foreign, plain, staged
from moneta_classify.pipeline_types import LinkContext, LinkRef, PipelineProposal
from moneta_contracts.enums import LinkType, TxnType

_CARDS = frozenset({"CARD TESTE", "CARD OUTRO"})
_PART = ParentPart("joint", "casa", -10_000, Decimal("1.000"))
_DAY = date(2024, 6, 15)


def test_a_registered_purchase_hosts_a_fee_and_is_not_scored() -> None:
    """The candidate supplies the parent and gets no proposal of its own."""
    fee = staged("fee", "", "TAXA DE CONVERSAO", TxnType.FX_FEE, -100)
    old = foreign("old", "LOJA TESTE", "COMPRA LOJA TESTE", -10_000).link
    context = LinkContext((), _CARDS, {"old": (_PART,)}, (old,))
    proposals = classify_batch(plain((fee,), context))
    assert [item.line_id for item in proposals] == ["fee"]
    assert proposals[0].parts[0].category_code == "casa"
    assert proposals[0].link == LinkRef(LinkType.FX_FEE, parent_id="old")


def test_a_registered_fee_is_never_a_child() -> None:
    """A candidate can only host. It is not linked to a line of the file."""
    buy = foreign("buy", "LOJA TESTE", "COMPRA LOJA TESTE", -10_000)
    fee = staged("old", "", "TAXA DE CONVERSAO", TxnType.FX_FEE, -100).link
    proposals = classify_batch(plain((buy,), LinkContext((), _CARDS, {}, (fee,))))
    assert proposals[0].link is None


def test_a_registered_purchase_hosts_a_refund() -> None:
    """A purchase of an earlier file is found, and the line of this file wins a tie."""
    refund = staged("back", "LOJA TESTE", "DEVOLUCAO LOJA TESTE", TxnType.REFUND, 2000)
    refund = replace(refund, sign="credit")
    old = staged("old", "LOJA TESTE", "COMPRA LOJA TESTE", TxnType.PURCHASE, -10_000).link
    new = staged("new", "LOJA TESTE", "COMPRA LOJA TESTE", TxnType.PURCHASE, -10_000)
    context = LinkContext((), _CARDS, {"old": (_PART,)}, (old,))
    alone = classify_batch(plain((refund,), context))[0]
    assert alone.link == LinkRef(LinkType.REFUND, parent_id="old")
    together = _by_id(classify_batch(plain((new, refund), context)))
    assert together["back"].link == LinkRef(LinkType.REFUND, parent_id="new")
    assert together["new"].link is None


def test_each_card_pays_its_own_statement() -> None:
    """A statement explains only the debit that names its card."""
    statements = (
        StatementView("a", 5000, _DAY, "CARD TESTE"),
        StatementView("b", 5000, _DAY, "CARD OUTRO"),
    )
    lines = (
        staged("second", "CARD OUTRO", "DD CARD OUTRO", TxnType.DIRECT_DEBIT, -5000),
        staged("first", "CARD TESTE", "DD CARD TESTE", TxnType.DIRECT_DEBIT, -5000),
        staged("cash", "ATM TESTE", "LEVANTAMENTO", TxnType.WITHDRAWAL, -2000),
    )
    found = _by_id(classify_batch(plain(lines, LinkContext(statements, _CARDS, {}))))
    assert found["first"].link == LinkRef(LinkType.CARD_SETTLEMENT, statement_id="a")
    assert found["second"].link == LinkRef(LinkType.CARD_SETTLEMENT, statement_id="b")
    assert found["cash"].link is None


def test_a_debit_without_a_statement_names_no_link() -> None:
    """The category is still the settlement one."""
    debit = staged("pay", "CARD TESTE", "DD CARD TESTE", TxnType.DIRECT_DEBIT, -5000)
    proposal = classify_batch(plain((debit,), LinkContext((), _CARDS, {})))[0]
    assert proposal.parts[0].category_code == "cartao_credito"
    assert proposal.link is None


def _by_id(rows: tuple[PipelineProposal, ...]) -> dict[str, PipelineProposal]:
    """Index proposals by line."""
    return {item.line_id: item for item in rows}
