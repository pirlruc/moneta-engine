"""The linker step. A child copies its parent's split. Nothing is registered."""

from collections.abc import Mapping, Sequence
from decimal import Decimal

from moneta_classify.link_inherit import inherit
from moneta_classify.link_model import InheritedAllocation, ParentPart
from moneta_classify.pipeline_finish import Ask, Body, Why, finish, whole
from moneta_classify.pipeline_links import LinkIndex
from moneta_classify.pipeline_types import PipelineLine, PipelineProposal
from moneta_classify.rule_eval import RuleResult
from moneta_contracts.enums import AllocationSource

_ONE = Decimal("1.000")
_WITHDRAWAL = "levantamento"


def linked(
    line: PipelineLine,
    index: LinkIndex,
    parts: Mapping[str, Sequence[ParentPart]],
    result: RuleResult,
    ask: Ask,
) -> PipelineProposal | None:
    """Return a linker proposal, with any matching tags added.

    Returns:
        The proposal, or nothing when no linker decided. A fee or refund whose parent has no
        parts is not decided here, so it never carries zero parts.
    """
    line_id = line.link.line_id
    if line_id in index.withdrawals:
        return _fixed(line, result, ask, _WITHDRAWAL, "cash_withdrawal")
    settlement = index.settlements.get(line_id)
    if settlement is not None:
        return _fixed(line, result, ask, settlement.category_code, "card_settlement")
    parent = index.parents.get(line_id)
    if parent is None or parent.parent_id is None:
        return None
    drafts = inherit(line.link.amount_minor, parts.get(parent.parent_id, ()))
    if not drafts:
        return None
    return _inherited(line, result, ask, drafts, parent.link_type.value)


def as_parent_parts(proposal: PipelineProposal) -> tuple[ParentPart, ...]:
    """Read a proposal of this batch as the parts a child copies.

    Returns:
        One parent part per draft, with the weaker of the two confidences.
    """
    confidence = min(proposal.scope_confidence, proposal.label_confidence)
    return tuple(
        ParentPart(
            part.scope_code,
            part.category_code,
            part.amount_minor,
            confidence,
            part.subcategory_code,
        )
        for part in proposal.parts
    )


def _fixed(
    line: PipelineLine,
    result: RuleResult,
    ask: Ask,
    category: str,
    linker: str,
) -> PipelineProposal:
    """Propose one system category for the whole amount.

    Returns:
        A linker proposal.
    """
    part = whole(line, category, AllocationSource.INHERITED, result.tags, line.default_scope)
    return finish(
        line,
        ask,
        Body("linker", (part,), _ONE, _ONE, False),
        Why(result, linker=linker),
    )


def _inherited(
    line: PipelineLine,
    result: RuleResult,
    ask: Ask,
    parts: Sequence[InheritedAllocation],
    linker: str,
) -> PipelineProposal:
    """Copy inherited drafts onto this line.

    Returns:
        A linker proposal.
    """
    drafts = tuple(part.draft.model_copy(update={"tags": list(result.tags)}) for part in parts)
    confidence = parts[0].confidence
    return finish(
        line,
        ask,
        Body("linker", drafts, confidence, confidence, False),
        Why(result, linker=linker),
    )
