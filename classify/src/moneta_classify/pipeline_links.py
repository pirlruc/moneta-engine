"""Index linker proposals by line. A link does not register either side."""

from dataclasses import dataclass

from moneta_classify.link_cash import propose_withdrawal
from moneta_classify.link_fx import propose_fx
from moneta_classify.link_model import (
    LinkLine,
    ProposedLink,
    RefundProposal,
    SettlementProposal,
    WithdrawalProposal,
)
from moneta_classify.link_refund import propose_refunds
from moneta_classify.link_settlement import propose_settlements
from moneta_classify.pipeline_types import LinkContext, PipelineLine


@dataclass(frozen=True)
class LinkIndex:
    """Decisive linker proposals. A refund that still needs history is absent."""

    fx: dict[str, ProposedLink]
    refunds: dict[str, RefundProposal]
    settlements: dict[str, SettlementProposal]
    withdrawals: dict[str, WithdrawalProposal]


def index_links(lines: tuple[PipelineLine, ...], context: LinkContext) -> LinkIndex:
    """Run the four linkers over the batch.

    Returns:
        Proposals keyed by the line they would label.
    """
    raw = tuple(line.link for line in lines)
    return LinkIndex(
        fx={item.from_id: item for item in propose_fx(raw, context.parent_parts)},
        refunds=_refunds(raw, context),
        settlements=_settlements(raw, context),
        withdrawals=_withdrawals(raw),
    )


def _refunds(lines: tuple[LinkLine, ...], context: LinkContext) -> dict[str, RefundProposal]:
    """Keep refunds that found a parent.

    Returns:
        Those proposals, keyed by the refund line.
    """
    found = propose_refunds(lines, context.parent_parts)
    return {item.link.from_id: item for item in found if item.link is not None}


def _settlements(
    lines: tuple[LinkLine, ...],
    context: LinkContext,
) -> dict[str, SettlementProposal]:
    """Match card-settlement debits.

    Returns:
        One proposal per debit the linker recognized.
    """
    found = propose_settlements(lines, context.statements, context.settlement_merchant)
    return {item.line_id: item for item in found}


def _withdrawals(lines: tuple[LinkLine, ...]) -> dict[str, WithdrawalProposal]:
    """Describe cash mirrors. The mirror is created only on confirmation.

    Returns:
        One proposal per withdrawal.
    """
    found = [propose_withdrawal(line) for line in lines]
    return {item.line_id: item for item in found if item is not None}
