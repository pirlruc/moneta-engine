"""One line's proposal. The first decisive step wins."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal

from moneta_classify.evaluate import months_before
from moneta_classify.history import match_history
from moneta_classify.history_types import HistoryQuery, PastLine
from moneta_classify.link_model import ParentPart
from moneta_classify.model import ModelScore
from moneta_classify.pipeline_finish import Ask, Body, Why, cap_at_medium, finish, whole
from moneta_classify.pipeline_linked import linked
from moneta_classify.pipeline_links import LinkIndex
from moneta_classify.pipeline_rows import as_rule
from moneta_classify.pipeline_types import (
    HistoryExplain,
    ModelExplain,
    PipelineInput,
    PipelineLine,
    PipelineProposal,
)
from moneta_classify.rule_eval import RuleResult, evaluate
from moneta_classify.splitter import apply_template
from moneta_contracts.api import AllocationDraft
from moneta_contracts.enums import AllocationSource, TxnType
from moneta_contracts.errors import ContractInvalid
from moneta_contracts.rule_actions import ClassifyAction, SplitAction
from moneta_contracts.templates import TemplatePart

_ONE = Decimal("1.000")
_ZERO = Decimal("0.000")
_HISTORY_MONTHS = 24
_FALLBACK = "varias"
_UNUSABLE = "template_unusable"
_PURCHASE_SIGN = "debit"


@dataclass(frozen=True)
class Prepared:
    """What every line of one batch reads."""

    data: PipelineInput
    index: LinkIndex
    past: Mapping[tuple[str, str], tuple[PastLine, ...]]
    scores: Mapping[str, ModelScore]
    explain: bool


def decide(
    line: PipelineLine,
    batch: Prepared,
    parts: Mapping[str, Sequence[ParentPart]],
) -> PipelineProposal:
    """Apply linkers, rules, history, the model, then the account default.

    A refund that did not copy a purchase reads the merchant's purchases and stays at most
    at medium.

    Returns:
        The proposal. It does not register the line.
    """
    result = evaluate(batch.data.rules, as_rule(line), explain=batch.explain)
    ask = Ask(batch.data.threshold, batch.explain)
    proposal = linked(line, batch.index, parts, result, ask)
    if proposal is None:
        proposal = _unlinked(line, batch, result, ask)
        if line.link.txn_type is TxnType.REFUND:
            proposal = cap_at_medium(proposal, ask.threshold)
    return replace(proposal, link=batch.index.reference(line.link.line_id))


def _unlinked(
    line: PipelineLine,
    batch: Prepared,
    result: RuleResult,
    ask: Ask,
) -> PipelineProposal:
    """Apply rules, history, the model, then the account default.

    Returns:
        The proposal of the first step that decides.
    """
    action = result.action
    if isinstance(action, ClassifyAction):
        return _classify(line, result, action, ask)
    if isinstance(action, SplitAction):
        found, ask = _split(line, result, action, batch.data.templates, ask)
        if found is not None:
            return found
    found = _history(line, batch.past, result, ask)
    if found is not None:
        return found
    score = batch.scores.get(line.link.line_id)
    if score is not None:
        return _model(line, score, result, ask)
    return _fallback(line, result, ask)


def _classify(
    line: PipelineLine,
    result: RuleResult,
    action: ClassifyAction,
    ask: Ask,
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
    return finish(
        line,
        ask,
        Body("rule", (part,), _ONE, _ONE, action.scope_code is None),
        Why(result, rule_id=result.decided_by, version=result.version),
    )


def _split(
    line: PipelineLine,
    result: RuleResult,
    action: SplitAction,
    templates: Mapping[str, Sequence[TemplatePart]],
    ask: Ask,
) -> tuple[PipelineProposal | None, Ask]:
    """Apply the named template.

    Returns:
        A rule proposal, or nothing when the template is missing or cannot divide the line,
        and the question the later steps answer. An unusable template is noted on it.
    """
    template = templates.get(str(action.template_id))
    if template is None:
        return None, ask
    try:
        drafts = apply_template(line.link.amount_minor, template)
    except ContractInvalid:
        return None, replace(ask, notes=(_UNUSABLE,))
    tagged = tuple(part.model_copy(update={"tags": list(result.tags)}) for part in drafts)
    proposal = finish(
        line,
        ask,
        Body("rule", tagged, _ONE, _ONE, False),
        Why(result, rule_id=result.decided_by, version=result.version),
    )
    return proposal, ask


def _history(
    line: PipelineLine,
    past: Mapping[tuple[str, str], tuple[PastLine, ...]],
    result: RuleResult,
    ask: Ask,
) -> PipelineProposal | None:
    """Propose a repeated label or a stable split.

    Returns:
        A history proposal, or nothing when the merchant is too thin.
    """
    query = _query(line)
    hit = match_history(query, past.get((query.merchant_key, query.sign), ()))
    if hit is None:
        return None
    parts = tuple(part.model_copy(update={"tags": list(result.tags)}) for part in hit.parts)
    detail = HistoryExplain(hit.count, hit.share)
    return finish(
        line,
        ask,
        Body("history", parts, hit.confidence, hit.confidence, False),
        Why(result, history=detail),
    )


def _model(
    line: PipelineLine,
    score: ModelScore,
    result: RuleResult,
    ask: Ask,
) -> PipelineProposal:
    """Propose the leading scope and category.

    Returns:
        A model proposal for the whole amount.
    """
    category, subcategory = _codes(score.label.top[0])
    part = whole(line, category, AllocationSource.MODEL, result.tags, score.scope.top[0])
    copied = part.model_copy(update={"subcategory_code": subcategory})
    return finish(
        line,
        ask,
        Body("model", (copied,), score.scope.confidence, score.label.confidence, False),
        Why(result, model=ModelExplain(score.scope.ranked, score.label.ranked)),
    )


def _fallback(line: PipelineLine, result: RuleResult, ask: Ask) -> PipelineProposal:
    """Propose category `varias` and the account's default scope.

    Returns:
        A zero-confidence proposal marked as the account default.
    """
    part = whole(line, _FALLBACK, AllocationSource.MODEL, result.tags, line.default_scope)
    return finish(
        line,
        ask,
        Body("fallback", (part,), _ZERO, _ZERO, True),
        Why(result),
    )


def _query(line: PipelineLine) -> HistoryQuery:
    """Build the history query for one line.

    A refund asks for the merchant's purchases.

    Returns:
        The merchant, sign, amount, the start of the 24-month window, and the line itself,
        which does not vote.
    """
    refund = line.link.txn_type is TxnType.REFUND
    return HistoryQuery(
        merchant_key=line.link.key.merchant_key,
        sign=_PURCHASE_SIGN if refund else line.sign,
        amount_minor=line.link.amount_minor,
        since=months_before(line.link.value_date, _HISTORY_MONTHS),
        exclude=line.link.line_id,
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
