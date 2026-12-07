"""Synthetic FX-fee scenarios. Nothing is registered."""

from datetime import date
from decimal import Decimal

from moneta_classify.link_fx import propose_fx
from moneta_classify.link_model import FxTrace, LineKey, LinkLine, ParentPart
from moneta_contracts.api import check_allocations
from moneta_contracts.enums import AllocationSource, TxnType

_PARTS = {
    "buy": (
        ParentPart("joint", "casa", -6_000, Decimal("0.91"), "imi_a"),
        ParentPart("personal", "casa", -4_000, Decimal("0.80")),
    )
}


def test_a_conversion_fee_inherits_the_purchase_split() -> None:
    """A one percent fee copies the purchase ratios and confidence."""
    lines = (_purchase("buy", 15, -10_000), _fee("fee", 15, -100, "TAXA DE CONVERSAO"))
    link = propose_fx(lines, _PARTS)[0]
    drafts = [item.draft for item in link.parts]
    check_allocations(-100, drafts)
    assert link.to_id == "buy"
    assert [item.amount_minor for item in drafts] == [-60, -40]
    assert drafts[0].source is AllocationSource.INHERITED
    assert link.parts[0].confidence == Decimal("0.91")


def test_an_equal_fee_uses_the_earlier_purchase() -> None:
    """The same ratio on two days keeps the earlier purchase."""
    lines = (
        _purchase("late", 12, -10_000),
        _purchase("early", 10, -10_000),
        _fee("fee", 11, -100, "TAXA DE CONVERSAO"),
    )
    assert propose_fx(lines, _PARTS)[0].to_id == "early"


def test_a_distant_or_local_purchase_is_not_a_host() -> None:
    """A purchase outside the day window, or with no foreign trace, is skipped."""
    distant = (_purchase("buy", 8, -10_000), _fee("fee", 11, -100, "TAXA DE CONVERSAO"))
    local = LinkLine(
        "buy",
        LineKey("acct", "LOJA TESTE"),
        date(2024, 1, 15),
        "COMPRA LOJA TESTE",
        TxnType.PURCHASE,
        -10_000,
    )
    plain = (local, _fee("fee", 15, -100, "TAXA DE CONVERSAO"))
    wide = (_purchase("buy", 15, -10_000), _fee("fee", 15, -140, "TAXA DE CONVERSAO"))
    assert not propose_fx(distant, _PARTS)
    assert not propose_fx(plain, _PARTS)
    assert not propose_fx(wide, _PARTS)


def test_a_prior_fee_merchant_can_host_without_a_currency() -> None:
    """A merchant that already had a fee stays a candidate."""
    purchase = _purchase("buy", 15, -10_000)
    host = LinkLine(
        purchase.line_id,
        purchase.key,
        purchase.value_date,
        purchase.description_norm,
        purchase.txn_type,
        purchase.amount_minor,
        FxTrace(None, True),
    )
    lines = (host, _fee("fee", 15, -100, "TAXA DE CONVERSAO"))
    assert propose_fx(lines, _PARTS)[0].to_id == "buy"


def test_stamp_duty_chains_to_the_purchase() -> None:
    """Stamp duty follows the conversion fee back to the purchase."""
    lines = (
        _purchase("buy", 15, -10_000),
        _fee("fee", 15, -100, "TAXA DE CONVERSAO"),
        _fee("stamp", 15, -4, "IMPOSTO DO SELO SOBRE TAXA DE CONVERSAO"),
    )
    links = propose_fx(lines, _PARTS)
    assert [item.from_id for item in links] == ["fee", "stamp"]
    assert links[1].to_id == "buy"
    assert [item.draft.amount_minor for item in links[1].parts] == [-2, -2]


def test_a_worse_or_unusable_purchase_loses() -> None:
    """A zero, another account, or a worse ratio does not take the fee."""
    fee = _fee("fee", 11, -100, "TAXA DE CONVERSAO")
    closer = _purchase("closer", 12, -10_000)
    worse = _purchase("worse", 10, -8_333)
    zero = _purchase("zero", 11, 0)
    other = LinkLine(
        "other",
        LineKey("other-acct", "LOJA TESTE"),
        date(2024, 1, 11),
        "COMPRA LOJA TESTE",
        TxnType.PURCHASE,
        -10_000,
        FxTrace("USD"),
    )
    links = propose_fx((closer, worse, zero, other, fee), _PARTS)
    assert links[0].to_id == "closer"


def test_the_same_day_keeps_the_earlier_purchase() -> None:
    """Equal ratios on one day keep the purchase that appeared first."""
    lines = (
        _purchase("first", 15, -10_000),
        _purchase("second", 15, -10_000),
        _fee("fee", 15, -100, "TAXA DE CONVERSAO"),
    )
    assert propose_fx(lines, _PARTS)[0].to_id == "first"


def test_stamp_duty_without_a_conversion_link_is_omitted() -> None:
    """A stamp with no chained purchase produces no link."""
    lines = (_fee("stamp", 15, -4, "IMPOSTO DO SELO SOBRE TAXA DE CONVERSAO"),)
    assert not propose_fx(lines, _PARTS)


def _purchase(line_id: str, day: int, amount: int) -> LinkLine:
    """Build a foreign purchase.

    Returns:
        The line.
    """
    return LinkLine(
        line_id,
        LineKey("acct", "LOJA TESTE"),
        date(2024, 1, day),
        "COMPRA LOJA TESTE",
        TxnType.PURCHASE,
        amount,
        FxTrace("USD"),
    )


def _fee(line_id: str, day: int, amount: int, description: str) -> LinkLine:
    """Build a fee line.

    Returns:
        The line.
    """
    return LinkLine(
        line_id,
        LineKey("acct", ""),
        date(2024, 1, day),
        description,
        TxnType.FX_FEE,
        amount,
    )
