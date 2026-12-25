"""Synthetic card-settlement scenarios. Nothing is registered."""

from datetime import date

from moneta_classify.link_model import LineKey, LinkLine, Reconciliation, StatementView
from moneta_classify.link_settlement import propose_settlements
from moneta_contracts.enums import CategoryKind, TxnType

_KEY = "CARD TESTE"
_CARDS = frozenset({_KEY})


def test_an_equal_statement_reconciles() -> None:
    """A debit that matches a nearby statement is reconciled at zero difference."""
    lines = (_debit("pay", 15, -5_000),)
    statements = (_statement("st", 15, 5_000),)
    proposal = propose_settlements(lines, statements, _CARDS)[0]
    assert proposal.status is Reconciliation.RECONCILED
    assert proposal.difference_minor == 0
    assert proposal.statement_id == "st"
    assert proposal.category_code == "cartao_credito"
    assert proposal.category_kind is CategoryKind.SETTLEMENT


def test_a_different_amount_reports_the_gap() -> None:
    """A nearby statement with another amount keeps the difference."""
    lines = (_debit("pay", 15, -5_000),)
    statements = (_statement("st", 15, 4_500),)
    proposal = propose_settlements(lines, statements, _CARDS)[0]
    assert proposal.status is Reconciliation.AMOUNT_MISMATCH
    assert proposal.difference_minor == -500
    assert proposal.statement_id == "st"


def test_a_missing_or_distant_statement_is_reported() -> None:
    """No statement, or one due six days away, is missing."""
    debit = (_debit("pay", 15, -5_000),)
    missing = propose_settlements(debit, (), _CARDS)[0]
    distant = propose_settlements(debit, (_statement("st", 21, 5_000),), _CARDS)[0]
    other = propose_settlements(debit, (_statement("st", 15, 5_000),), frozenset({"OTHER"}))
    assert missing.status is Reconciliation.MISSING_STATEMENT
    assert missing.statement_id is None
    assert distant.status is Reconciliation.MISSING_STATEMENT
    assert not other


def test_a_purchase_is_not_a_settlement_debit() -> None:
    """A purchase beside a debit does not become a settlement."""
    purchase = LinkLine(
        "buy",
        LineKey("bank", _KEY),
        date(2024, 1, 15),
        "COMPRA LOJA TESTE",
        TxnType.PURCHASE,
        -5_000,
    )
    lines = (purchase, _debit("pay", 15, -5_000))
    proposals = propose_settlements(lines, (_statement("st", 15, 5_000),), _CARDS)
    assert [item.line_id for item in proposals] == ["pay"]


def test_a_statement_is_used_once() -> None:
    """The earlier debit takes the only matching statement."""
    lines = (_debit("late", 16, -5_000), _debit("early", 15, -5_000))
    proposals = propose_settlements(lines, (_statement("st", 15, 5_000),), _CARDS)
    assert [item.line_id for item in proposals] == ["early", "late"]
    assert proposals[0].status is Reconciliation.RECONCILED
    assert proposals[1].status is Reconciliation.MISSING_STATEMENT


def _debit(line_id: str, day: int, amount: int) -> LinkLine:
    """Build a settlement debit.

    Returns:
        The line.
    """
    return LinkLine(
        line_id,
        LineKey("bank", _KEY),
        date(2024, 1, day),
        "DD CARD TESTE",
        TxnType.DIRECT_DEBIT,
        amount,
    )


def _statement(statement_id: str, day: int, amount: int) -> StatementView:
    """Build a statement total.

    Returns:
        The view.
    """
    return StatementView(statement_id, amount, date(2024, 1, day))
