"""One line's proposal. The first decisive step wins."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from moneta_classify.evaluate import months_before
from moneta_classify.history import match_history
from moneta_classify.history_types import HistoryQuery, PastLine
from moneta_classify.link_model import InheritedAllocation
from moneta_classify.model import ModelScore
from moneta_classify.pipeline_links import LinkIndex
from moneta_classify.pipeline_rows import as_rule
from moneta_classify.pipeline_types import (
    Explanation,
    HistoryExplain,
    ModelExplain,
    PipelineInput,
    PipelineLine,
    PipelineProposal,
    RuleExplain,
)
from moneta_classify.rule_eval import RuleResult, evaluate
from moneta_classify.splitter import apply_template
from moneta_contracts.api import AllocationDraft
from moneta_contracts.enums import AllocationSource, ConfidenceBand
from moneta_contracts.money import confidence_band
from moneta_contracts.rule_actions import ClassifyAction, SplitAction
from moneta_contracts.templates import TemplatePart

_ONE = Decimal("1.000")
_ZERO = Decimal("0.000")
_HISTORY_MONTHS = 24
_FALLBACK = "varias"
_WITHDRAWAL = "levantamento"


@dataclass(frozen=True)
class _Ask:
    """Whether this line should carry an explanation."""

    threshold: Decimal
    explain: bool


@dataclass(frozen=True)
class _Body:
    """The allocations and the two confidences."""

    source: str
    parts: tuple[AllocationDraft, ...]
    scope: Decimal
    label: Decimal
    default_scope: bool


@dataclass(frozen=True)
class _Why:
    """Explanation pieces. They are omitted when explain is false."""

    explain: bool
    result: RuleResult
    linker: str | None = None
    rule_id: str | None = None
    version: int | None = None
    history: HistoryExplain | None = None
    model: ModelExplain | None = None


def decide(
    line: PipelineLine,
    data: PipelineInput,
    index: LinkIndex,
    score: ModelScore | None,
    *,
    explain: bool,
) -> PipelineProposal:
    """Apply linkers, rules, history, the model, then the account default.

    Returns:
        The proposal. It does not register the line.
    """
    result = evaluate(data.rules, as_rule(line), explain=explain)
    found = _linker(line, index, result, data.threshold, explain=explain)
    if found is not None:
        return found
    found = _rule(line, result, data.templates, data.threshold, explain=explain)
    if found is not None:
        return found
    found = _history(line, data.past, result, data.threshold, explain=explain)
    if found is not None:
        return found
    if score is not None:
        return _model(line, score, result, data.threshold, explain=explain)
    return _fallback(line, result, data.threshold, explain=explain)


def _linker(
    line: PipelineLine,
    index: LinkIndex,
    result: RuleResult,
    threshold: Decimal,
    *,
    explain: bool,
) -> PipelineProposal | None:
    """Return a linker proposal, with any matching tags added.

    Returns:
        The proposal, or nothing when no linker decided.
    """
    ask = _Ask(threshold, explain)
    withdrawal = index.withdrawals.get(line.link.line_id)
    if withdrawal is not None:
        return _fixed(line, result, ask, _WITHDRAWAL, "cash_withdrawal")
    settlement = index.settlements.get(line.link.line_id)
    if settlement is not None:
        return _fixed(line, result, ask, settlement.category_code, "card_settlement")
    refund = index.refunds.get(line.link.line_id)
    if refund is not None and refund.link is not None:
        return _inherited(line, result, ask, refund.link.parts, "refund")
    fx = index.fx.get(line.link.line_id)
    if fx is None or not fx.parts:
        return None
    return _inherited(line, result, ask, fx.parts, fx.link_type.value)


def _fixed(
    line: PipelineLine,
    result: RuleResult,
    ask: _Ask,
    category: str,
    linker: str,
) -> PipelineProposal:
    """Propose one system category for the whole amount.

    Returns:
        A linker proposal.
    """
    part = _whole(line, category, AllocationSource.INHERITED, result.tags, line.default_scope)
    return _finish(
        line,
        ask.threshold,
        _Body("linker", (part,), _ONE, _ONE, False),
        _Why(ask.explain, result, linker=linker),
    )


def _inherited(
    line: PipelineLine,
    result: RuleResult,
    ask: _Ask,
    parts: tuple[InheritedAllocation, ...],
    linker: str,
) -> PipelineProposal:
    """Copy inherited drafts onto this line.

    Returns:
        A linker proposal.
    """
    drafts = tuple(part.draft.model_copy(update={"tags": list(result.tags)}) for part in parts)
    confidence = parts[0].confidence if parts else _ONE
    return _finish(
        line,
        ask.threshold,
        _Body("linker", drafts, confidence, confidence, False),
        _Why(ask.explain, result, linker=linker),
    )


def _rule(
    line: PipelineLine,
    result: RuleResult,
    templates: Mapping[str, Sequence[TemplatePart]],
    threshold: Decimal,
    *,
    explain: bool,
) -> PipelineProposal | None:
    """Propose the winning classify or split rule.

    Returns:
        The proposal, or nothing when no rule decided or the template is missing.
    """
    action = result.action
    if isinstance(action, ClassifyAction):
        return _classify(line, result, action, threshold, explain=explain)
    if isinstance(action, SplitAction):
        return _split(line, result, action, templates, _Ask(threshold, explain))
    return None


def _classify(
    line: PipelineLine,
    result: RuleResult,
    action: ClassifyAction,
    threshold: Decimal,
    *,
    explain: bool,
) -> PipelineProposal:
    """Propose the rule's category for the whole amount.

    Returns:
        A rule proposal.
    """
    scope = action.scope_code or line.default_scope
    part = AllocationDraft(
        scope_code=scope,
        category_code=action.category_code,
        subcategory_code=action.subcategory_code,
        beneficiary_id=action.beneficiary_id,
        amount_minor=line.link.amount_minor,
        source=AllocationSource.RULE,
        tags=list(result.tags),
    )
    return _finish(
        line,
        threshold,
        _Body("rule", (part,), _ONE, _ONE, action.scope_code is None),
        _Why(explain, result, rule_id=result.decided_by, version=result.version),
    )


def _split(
    line: PipelineLine,
    result: RuleResult,
    action: SplitAction,
    templates: Mapping[str, Sequence[TemplatePart]],
    ask: _Ask,
) -> PipelineProposal | None:
    """Apply the named template.

    Returns:
        A rule proposal, or nothing when the caller did not supply the template.
    """
    template = templates.get(str(action.template_id))
    if template is None:
        return None
    drafts = tuple(apply_template(line.link.amount_minor, template))
    tagged = tuple(part.model_copy(update={"tags": list(result.tags)}) for part in drafts)
    return _finish(
        line,
        ask.threshold,
        _Body("rule", tagged, _ONE, _ONE, False),
        _Why(ask.explain, result, rule_id=result.decided_by, version=result.version),
    )


def _history(
    line: PipelineLine,
    past: tuple[PastLine, ...],
    result: RuleResult,
    threshold: Decimal,
    *,
    explain: bool,
) -> PipelineProposal | None:
    """Propose a repeated label or a stable split.

    Returns:
        A history proposal, or nothing when the merchant is too thin.
    """
    hit = match_history(_query(line), past)
    if hit is None:
        return None
    parts = tuple(part.model_copy(update={"tags": list(result.tags)}) for part in hit.parts)
    detail = HistoryExplain(hit.count, hit.share)
    return _finish(
        line,
        threshold,
        _Body("history", parts, hit.confidence, hit.confidence, False),
        _Why(explain, result, history=detail),
    )


def _model(
    line: PipelineLine,
    score: ModelScore,
    result: RuleResult,
    threshold: Decimal,
    *,
    explain: bool,
) -> PipelineProposal:
    """Propose the leading scope and category.

    Returns:
        A model proposal for the whole amount.
    """
    category, subcategory = _codes(score.label.top[0])
    part = _whole(line, category, AllocationSource.MODEL, result.tags, score.scope.top[0])
    copied = part.model_copy(update={"subcategory_code": subcategory})
    return _finish(
        line,
        threshold,
        _Body("model", (copied,), score.scope.confidence, score.label.confidence, False),
        _Why(explain, result, model=ModelExplain(score.scope.ranked, score.label.ranked)),
    )


def _fallback(
    line: PipelineLine,
    result: RuleResult,
    threshold: Decimal,
    *,
    explain: bool,
) -> PipelineProposal:
    """Propose category `varias` and the account's default scope.

    Returns:
        A zero-confidence proposal marked as the account default.
    """
    part = _whole(line, _FALLBACK, AllocationSource.MODEL, result.tags, line.default_scope)
    return _finish(
        line,
        threshold,
        _Body("fallback", (part,), _ZERO, _ZERO, True),
        _Why(explain, result),
    )


def _query(line: PipelineLine) -> HistoryQuery:
    """Build the history query for one line.

    Returns:
        The merchant, sign, amount, and the start of the 24-month window.
    """
    return HistoryQuery(
        merchant_key=line.link.key.merchant_key,
        sign=line.sign,
        amount_minor=line.link.amount_minor,
        since=months_before(line.link.value_date, _HISTORY_MONTHS),
    )


def _whole(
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


def _codes(label: str) -> tuple[str, str | None]:
    """Split a `category|subcategory` label.

    Returns:
        The category, and the subcategory when it is not the catch-all.
    """
    category, _, subcategory = label.partition("|")
    if subcategory in {"", "*"}:
        return category, None
    return category, subcategory


def _finish(line: PipelineLine, threshold: Decimal, body: _Body, why: _Why) -> PipelineProposal:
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
        _detail(body, why, threshold),
    )


def _detail(body: _Body, why: _Why, threshold: Decimal) -> Explanation | None:
    """Build the explanation.

    Returns:
        Nothing when the caller did not ask for one.
    """
    if not why.explain:
        return None
    rule = RuleExplain(
        why.rule_id,
        why.version,
        why.result.tag_rules,
        why.result.tags,
        why.result.trace,
    )
    return Explanation(
        step=body.source,
        band=_band(body.scope, body.label, threshold),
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
