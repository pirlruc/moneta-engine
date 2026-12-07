"""Synthetic refund scenarios. Nothing is registered."""

from datetime import date

from moneta_classify.link_model import LineKey, LinkLine
from moneta_classify.link_refund import propose_refunds
from moneta_contracts.enums import ConfidenceBand, TxnType


def test_a_refund_uses_the_latest_large_enough_purchase() -> None:
    """The newer purchase wins when both can cover the refund."""
    lines = (
        _purchase("old", date(2024, 1, 1), -8_000),
        _purchase("new", date(2024, 1, 10), -5_000),
        _refund("back", date(2024, 1, 20), 3_000),
    )
    link = propose_refunds(lines, {})[0].link
    assert link is not None
    assert link.to_id == "new"


def test_the_later_same_day_purchase_wins() -> None:
    """Input order breaks a tie on the same day."""
    day = date(2024, 1, 15)
    lines = (
        _purchase("first", day, -5_000),
        _purchase("second", day, -5_000),
        _refund("back", day, 1_000),
    )
    link = propose_refunds(lines, {})[0].link
    assert link is not None
    assert link.to_id == "second"


def test_an_older_purchase_does_not_replace_a_newer_one() -> None:
    """A purchase listed later, but dated earlier, stays the loser."""
    lines = (
        _purchase("new", date(2024, 1, 10), -5_000),
        _purchase("old", date(2024, 1, 1), -8_000),
        _refund("back", date(2024, 1, 20), 1_000),
    )
    link = propose_refunds(lines, {})[0].link
    assert link is not None
    assert link.to_id == "new"


def test_a_future_or_other_merchant_is_not_a_host() -> None:
    """A later purchase, or another merchant, leaves the refund for history."""
    future = (
        _purchase("buy", date(2024, 1, 20), -5_000),
        _refund("back", date(2024, 1, 15), 1_000),
    )
    other = LinkLine(
        "buy",
        LineKey("acct", "OUTRA"),
        date(2024, 1, 10),
        "COMPRA OUTRA",
        TxnType.PURCHASE,
        -5_000,
    )
    lines = (other, _refund("back", date(2024, 1, 15), 1_000))
    assert propose_refunds(future, {})[0].link is None
    assert propose_refunds(lines, {})[0].link is None


def test_an_old_or_small_purchase_is_not_a_host() -> None:
    """A purchase outside 120 days, or smaller than the refund, is skipped."""
    old = (
        _purchase("buy", date(2024, 1, 1), -5_000),
        _refund("back", date(2024, 5, 1), 1_000),
    )
    small = (
        _purchase("buy", date(2024, 1, 15), -100),
        _refund("back", date(2024, 1, 20), 200),
    )
    assert propose_refunds(old, {})[0].link is None
    assert propose_refunds(small, {})[0].needs_history is True


def test_a_refund_without_a_purchase_asks_history() -> None:
    """History may suggest a category, and the band stays at most medium."""
    proposal = propose_refunds((_refund("back", date(2024, 1, 15), 1_000),), {})[0]
    assert proposal.link is None
    assert proposal.needs_history is True
    assert proposal.confidence_cap is ConfidenceBand.MEDIUM


def _purchase(line_id: str, day: date, amount: int) -> LinkLine:
    """Build a purchase.

    Returns:
        The line.
    """
    return LinkLine(
        line_id,
        LineKey("acct", "LOJA TESTE"),
        day,
        "COMPRA LOJA TESTE",
        TxnType.PURCHASE,
        amount,
    )


def _refund(line_id: str, day: date, amount: int) -> LinkLine:
    """Build a refund.

    Returns:
        The line.
    """
    return LinkLine(
        line_id,
        LineKey("acct", "LOJA TESTE"),
        day,
        "DEV COMPRA LOJA TESTE",
        TxnType.REFUND,
        amount,
    )
