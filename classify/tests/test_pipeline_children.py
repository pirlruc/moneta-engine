"""Fees and refunds read their parent's parts. Nothing is registered."""

from dataclasses import replace
from decimal import Decimal

from moneta_classify.link_model import ParentPart
from moneta_classify.pipeline import classify_batch
from moneta_classify.pipeline_samples import batch, foreign, plain, staged
from moneta_classify.pipeline_types import LinkContext, PipelineLine, PipelineProposal
from moneta_contracts.enums import TxnType

_CARDS = frozenset({"CARD TESTE"})


def test_a_fee_inherits_a_split_parent_of_the_same_file() -> None:
    """The purchase is classified first, and the fee copies its 60/40 split."""
    purchase = foreign("buy", "LOJA DIVISAO", "COMPRA LOJA DIVISAO", -10_000)
    found = _by_id(classify_batch(batch((_fee(-100), purchase), model=False, include_split=True)))
    assert found["buy"].source == "rule"
    assert found["fee"].source == "linker"
    assert [part.amount_minor for part in found["fee"].parts] == [-60, -40]
    assert [part.category_code for part in found["fee"].parts] == ["casa", "comida"]


def test_a_stamp_inherits_through_the_conversion_fee() -> None:
    """Stamp duty follows the conversion fee back to the purchase."""
    purchase = foreign("buy", "LOJA DIVISAO", "COMPRA LOJA DIVISAO", -10_000)
    stamp = staged("duty", "", "IMPOSTO DO SELO SOBRE TAXA DE CONVERSAO", TxnType.FX_FEE, -4)
    data = batch((purchase, _fee(-100), stamp), model=False, include_split=True)
    found = _by_id(classify_batch(data))
    assert [part.amount_minor for part in found["duty"].parts] == [-2, -2]


def test_a_refund_of_the_same_file_never_has_zero_parts() -> None:
    """The refund copies the purchase proposal and its confidence."""
    purchase = staged("buy", "LOJA TESTE", "COMPRA LOJA TESTE", TxnType.PURCHASE, -5000)
    found = _by_id(classify_batch(plain((purchase, _refund(2000)), _context())))
    assert [part.amount_minor for part in found["back"].parts] == [2000]
    assert found["back"].parts[0].category_code == "varias"
    assert found["back"].label_confidence == Decimal("0.000")


def test_a_parent_without_usable_parts_lets_the_child_fall_through() -> None:
    """A parent whose parts are all zero decides nothing for its child."""
    purchase = staged("buy", "LOJA TESTE", "COMPRA LOJA TESTE", TxnType.PURCHASE, -5000)
    empty = ParentPart("joint", "casa", 0, Decimal("1.000"))
    context = _context({"buy": (empty,)})
    found = _by_id(classify_batch(plain((purchase, _refund(2000)), context)))
    assert found["back"].source == "fallback"
    assert [part.amount_minor for part in found["back"].parts] == [2000]


def test_parts_the_caller_holds_win_over_the_parent_proposal() -> None:
    """An edited purchase is what its fee follows."""
    purchase = foreign("buy", "LOJA DIVISAO", "COMPRA LOJA DIVISAO", -10_000)
    held = ParentPart("personal", "saude", -10_000, Decimal("1.000"))
    data = batch((purchase, _fee(-100)), model=False, include_split=True)
    data = replace(data, links=LinkContext((), _CARDS, {"buy": (held,)}))
    found = _by_id(classify_batch(data))
    assert [part.category_code for part in found["fee"].parts] == ["saude"]


def _fee(amount: int) -> PipelineLine:
    """A conversion fee."""
    return staged("fee", "", "TAXA DE CONVERSAO", TxnType.FX_FEE, amount)


def _refund(amount: int) -> PipelineLine:
    """A refund of the test merchant."""
    line = staged("back", "LOJA TESTE", "DEVOLUCAO LOJA TESTE", TxnType.REFUND, amount)
    return replace(line, sign="credit")


def _context(parts: dict[str, tuple[ParentPart, ...]] | None = None) -> LinkContext:
    """No statement, and only the given parts."""
    return LinkContext((), _CARDS, parts or {})


def _by_id(rows: tuple[PipelineProposal, ...]) -> dict[str, PipelineProposal]:
    """Index proposals by line."""
    return {item.line_id: item for item in rows}
