"""Propose a cash mirror for a withdrawal. The mirror is created on confirmation."""

from moneta_classify.link_model import LinkLine, WithdrawalProposal
from moneta_contracts.enums import CategoryKind, LinkType, TxnType

_CATEGORY = "levantamento"


def propose_withdrawal(line: LinkLine) -> WithdrawalProposal | None:
    """Describe the cash-account mirror for a withdrawal.

    Returns:
        The proposal, or None when the line is not a withdrawal.
    """
    if line.txn_type is not TxnType.WITHDRAWAL:
        return None
    return WithdrawalProposal(
        line.line_id,
        _CATEGORY,
        CategoryKind.WITHDRAWAL,
        abs(line.amount_minor),
        LinkType.CASH_WITHDRAWAL,
    )
