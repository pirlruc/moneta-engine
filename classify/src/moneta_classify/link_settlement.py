"""Propose card-settlement links. The debit is not registered here."""

from collections.abc import Sequence

from moneta_classify.link_model import (
    LinkLine,
    Reconciliation,
    SettlementProposal,
    StatementView,
)
from moneta_classify.link_ratio import near
from moneta_contracts.enums import CategoryKind, TxnType

_CATEGORY = "cartao_credito"
_WINDOW = 5


def propose_settlements(
    lines: Sequence[LinkLine],
    statements: Sequence[StatementView],
    merchant_key: str,
) -> list[SettlementProposal]:
    """Match card-settlement debits to statements. Each statement is used once.

    Returns:
        One proposal per matching debit, earliest first.
    """
    rows = list(enumerate(lines))
    taken: set[str] = set()
    found: list[SettlementProposal] = []
    for _index, line in _debits(rows, merchant_key):
        found.append(_one(line, statements, taken))
    return found


def _debits(
    rows: Sequence[tuple[int, LinkLine]],
    merchant_key: str,
) -> list[tuple[int, LinkLine]]:
    """Return settlement debits, earliest first.

    Returns:
        The matching rows.
    """
    chosen = [(index, line) for index, line in rows if _is_settlement(line, merchant_key)]
    return sorted(chosen, key=lambda item: (item[1].value_date, item[0]))


def _is_settlement(line: LinkLine, merchant_key: str) -> bool:
    """Return whether a line is the card account's settlement debit.

    Returns:
        True for a direct debit with that merchant key.
    """
    if line.txn_type is not TxnType.DIRECT_DEBIT:
        return False
    return line.key.merchant_key == merchant_key


def _one(
    line: LinkLine,
    statements: Sequence[StatementView],
    taken: set[str],
) -> SettlementProposal:
    """Classify one debit against the remaining statements.

    Returns:
        Reconciled, a mismatch, or a missing statement.
    """
    window = [item for item in statements if _open(item, line, taken)]
    exact = [item for item in window if item.amount_debited_minor == abs(line.amount_minor)]
    if exact:
        chosen = min(exact, key=lambda item: (_gap(item, line), item.statement_id))
        taken.add(chosen.statement_id)
        return _status(line, chosen.statement_id, Reconciliation.RECONCILED, 0)
    if not window:
        return _status(line, None, Reconciliation.MISSING_STATEMENT, None)
    chosen = min(window, key=lambda item: (_amount_gap(item, line), item.statement_id))
    taken.add(chosen.statement_id)
    difference = chosen.amount_debited_minor - abs(line.amount_minor)
    return _status(line, chosen.statement_id, Reconciliation.AMOUNT_MISMATCH, difference)


def _open(item: StatementView, line: LinkLine, taken: set[str]) -> bool:
    """Return whether a statement is unused and due near the debit.

    Returns:
        True when the statement can still explain the debit.
    """
    if item.statement_id in taken:
        return False
    return near(item.due_date, line.value_date, _WINDOW)


def _gap(item: StatementView, line: LinkLine) -> int:
    """Return the days between a due date and the debit.

    Returns:
        The absolute day gap.
    """
    return abs((item.due_date - line.value_date).days)


def _amount_gap(item: StatementView, line: LinkLine) -> int:
    """Return how far a statement debit is from the bank debit.

    Returns:
        The absolute difference in minor units.
    """
    return abs(item.amount_debited_minor - abs(line.amount_minor))


def _status(
    line: LinkLine,
    statement_id: str | None,
    status: Reconciliation,
    difference: int | None,
) -> SettlementProposal:
    """Build the settlement proposal.

    Returns:
        The proposal. It does not register the debit.
    """
    return SettlementProposal(
        line.line_id,
        statement_id,
        status,
        difference,
        _CATEGORY,
        CategoryKind.SETTLEMENT,
    )
