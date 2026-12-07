"""Synthetic withdrawal scenarios. The cash mirror is not created."""

from datetime import date

from moneta_classify.link_cash import propose_withdrawal
from moneta_classify.link_model import LineKey, LinkLine
from moneta_contracts.enums import CategoryKind, LinkType, TxnType


def test_a_withdrawal_proposes_a_positive_cash_mirror() -> None:
    """The mirror amount is positive and waits for confirmation."""
    line = LinkLine(
        "cash",
        LineKey("bank", "ATM"),
        date(2024, 1, 15),
        "LEV ATM",
        TxnType.WITHDRAWAL,
        -5_000,
    )
    proposal = propose_withdrawal(line)
    assert proposal is not None
    assert proposal.category_code == "levantamento"
    assert proposal.category_kind is CategoryKind.WITHDRAWAL
    assert proposal.mirror_amount_minor == 5_000
    assert proposal.link_type is LinkType.CASH_WITHDRAWAL


def test_a_purchase_is_not_a_withdrawal() -> None:
    """Only a withdrawal proposes a cash mirror."""
    line = LinkLine(
        "buy",
        LineKey("bank", "LOJA TESTE"),
        date(2024, 1, 15),
        "COMPRA LOJA TESTE",
        TxnType.PURCHASE,
        -5_000,
    )
    assert propose_withdrawal(line) is None
