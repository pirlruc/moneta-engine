"""Turn the allocations of a step into a proposal. Nothing is registered."""

from dataclasses import dataclass, replace
from decimal import Decimal

from moneta_classify.pipeline_types import (
    Explanation,
    HistoryExplain,
    ModelExplain,
    PipelineLine,
    PipelineProposal,
    RuleExplain,
)
from moneta_classify.rule_eval import RuleResult
from moneta_contracts.api import AllocationDraft
from moneta_contracts.enums import AllocationSource, ConfidenceBand
from moneta_contracts.money import confidence_band

_STEP = Decimal("0.001")


@dataclass(frozen=True)
class Ask:
    """Whether this line should carry an explanation, and what was noted on the way."""

    threshold: Decimal
    explain: bool
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Body:
    """The allocations and the two confidences."""

    source: str
    parts: tuple[AllocationDraft, ...]
    scope: Decimal
    label: Decimal
    default_scope: bool


@dataclass(frozen=True)
class Why:
    """Explanation pieces. They are omitted when the caller did not ask."""

    result: RuleResult
    linker: str | None = None
    rule_id: str | None = None
    version: int | None = None
    history: HistoryExplain | None = None
    model: ModelExplain | None = None


def finish(line: PipelineLine, ask: Ask, body: Body, why: Why) -> PipelineProposal:
    """Attach the band and, when asked, the explanation.

    Returns:
        The proposal.
    """
    return PipelineProposal(
        line.link.line_id,
        body.source,
        body.parts,
        body.scope,
        body.label,
        _detail(ask, body, why),
    )


def whole(
    line: PipelineLine,
    category: str,
    source: AllocationSource,
    tags: tuple[str, ...],
    scope: str,
) -> AllocationDraft:
    """One part for the whole line.

    Returns:
        The draft.
    """
    return AllocationDraft(
        scope_code=scope,
        category_code=category,
        amount_minor=line.link.amount_minor,
        source=source,
        tags=list(tags),
    )


def cap_at_medium(proposal: PipelineProposal, threshold: Decimal) -> PipelineProposal:
    """Keep both confidences under the threshold.

    A caller derives the band from the two numbers, so the cap is on the numbers.

    Returns:
        The same proposal, whose band cannot be high.
    """
    ceiling = threshold - _STEP
    scope = min(proposal.scope_confidence, ceiling)
    label = min(proposal.label_confidence, ceiling)
    detail = proposal.explanation
    if detail is not None:
        detail = replace(detail, band=_band(scope, label, threshold))
    return replace(proposal, scope_confidence=scope, label_confidence=label, explanation=detail)


def _detail(ask: Ask, body: Body, why: Why) -> Explanation | None:
    """Build the explanation.

    Returns:
        Nothing when the caller did not ask for one.
    """
    if not ask.explain:
        return None
    rule = RuleExplain(
        why.rule_id,
        why.version,
        why.result.tag_rules,
        why.result.tags,
        why.result.trace,
        ask.notes,
    )
    return Explanation(
        step=body.source,
        band=_band(body.scope, body.label, ask.threshold),
        default_scope=body.default_scope,
        linker=why.linker,
        rule=rule,
        history=why.history,
        model=why.model,
    )


def _band(scope: Decimal, label: Decimal, threshold: Decimal) -> ConfidenceBand:
    """Band of the two heads.

    Returns:
        High, medium, or low. A band never confirms a line.
    """
    return confidence_band(scope, label, threshold)
