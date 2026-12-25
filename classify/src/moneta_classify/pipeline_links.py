"""Index linker proposals by line. A link does not register either side."""

from dataclasses import dataclass

from moneta_classify.link_cash import propose_withdrawal
from moneta_classify.link_fx import propose_fx
from moneta_classify.link_model import LinkLine, SettlementProposal, WithdrawalProposal
from moneta_classify.link_refund import propose_refunds
from moneta_classify.link_settlement import propose_settlements
from moneta_classify.pipeline_types import LinkContext, LinkRef, PipelineLine
from moneta_contracts.enums import LinkType


@dataclass(frozen=True)
class LinkIndex:
    """Linker proposals by line. A refund that found no purchase is absent."""

    parents: dict[str, LinkRef]
    settlements: dict[str, SettlementProposal]
    withdrawals: dict[str, WithdrawalProposal]

    def reference(self, line_id: str) -> LinkRef | None:
        """Name the other end of a line's link.

        Returns:
            The parent or the statement, or nothing when the line has no other end.
        """
        if line_id in self.withdrawals:
            return None
        settlement = self.settlements.get(line_id)
        if settlement is None:
            return self.parents.get(line_id)
        if settlement.statement_id is None:
            return None
        return LinkRef(LinkType.CARD_SETTLEMENT, statement_id=settlement.statement_id)


def index_links(lines: tuple[PipelineLine, ...], context: LinkContext) -> LinkIndex:
    """Run the four linkers over the batch.

    Returns:
        Proposals keyed by the line they would label.
    """
    raw = tuple(line.link for line in lines)
    return LinkIndex(
        parents=_parents(raw, context),
        settlements=_settlements(raw, context),
        withdrawals=_withdrawals(raw),
    )


def _parents(lines: tuple[LinkLine, ...], context: LinkContext) -> dict[str, LinkRef]:
    """Find the purchase of each fee and refund.

    Returns:
        One reference per child line.
    """
    fees = propose_fx(lines, context.parent_parts, context.candidates)
    refunds = propose_refunds(lines, context.parent_parts, context.candidates)
    found = [*fees, *(item.link for item in refunds if item.link is not None)]
    return {link.from_id: LinkRef(link.link_type, parent_id=link.to_id) for link in found}


def _settlements(
    lines: tuple[LinkLine, ...],
    context: LinkContext,
) -> dict[str, SettlementProposal]:
    """Match card-settlement debits.

    Returns:
        One proposal per debit the linker recognized.
    """
    found = propose_settlements(lines, context.statements, context.settlement_merchants)
    return {item.line_id: item for item in found}


def _withdrawals(lines: tuple[LinkLine, ...]) -> dict[str, WithdrawalProposal]:
    """Describe cash mirrors. The mirror is created only on confirmation.

    Returns:
        One proposal per withdrawal.
    """
    found = [propose_withdrawal(line) for line in lines]
    return {item.line_id: item for item in found if item is not None}
