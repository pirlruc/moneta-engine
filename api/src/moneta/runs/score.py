"""What one registered line would become. The line is not changed."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session as DbSession

from moneta.jobs.memory import current
from moneta.models import Account, Rule, Txn
from moneta.rules.check import parsed_action
from moneta.rules.facts import sign_of
from moneta.rules.sources import compile_active
from moneta_classify.link_model import FxTrace, LineKey, LinkLine
from moneta_classify.pipeline import classify_batch
from moneta_classify.pipeline_types import LinkContext, PipelineInput, PipelineLine
from moneta_classify.rule_eval import CompiledRuleset, SourceRule, compile_ruleset
from moneta_contracts.api import AllocationDraft
from moneta_contracts.enums import TxnType

_DECIDES = frozenset({"rule", "history", "model"})
_THRESHOLD = Decimal("0.850")


def rules_for(db: DbSession, kind: str, rule_id: UUID | None) -> CompiledRuleset | str:
    """Compile the rules a preview will run.

    Returns:
        The ruleset, or a problem code.
    """
    if kind == "ruleset":
        return compile_active(db)
    if rule_id is None:
        return "invalid_body"
    row = db.get(Rule, rule_id)
    if row is None:
        return "not_found"
    if row.priority is None:
        return "rule_invalid"
    action = parsed_action(row.action)
    if action is None:
        return "rule_invalid"
    source = SourceRule(str(row.id), row.priority, action, row.match, row.version, True)
    return compile_ruleset((source,))


def proposed(
    db: DbSession,
    txn: Txn,
    rules: CompiledRuleset,
) -> list[dict[str, object]] | None:
    """Run the pipeline for one registered line.

    Returns:
        The parts a decisive step proposed, or None when nothing decided.
    """
    account = db.get(Account, txn.account_id)
    if account is None:
        return None
    data = PipelineInput(
        (_line(txn, account.kind),),
        rules,
        (),
        current(),
        {},
        LinkContext((), "CARD TESTE", {}),
        _THRESHOLD,
    )
    proposal = classify_batch(data)[0]
    if proposal.source not in _DECIDES:
        return None
    return [_part(part) for part in proposal.parts]


def _line(txn: Txn, kind: str) -> PipelineLine:
    """Build the pipeline facts for one registered line.

    Returns:
        The line.
    """
    link = LinkLine(
        str(txn.id),
        LineKey(str(txn.account_id), txn.merchant_key),
        txn.value_date,
        txn.description_norm,
        TxnType(txn.txn_type),
        txn.amount_minor,
        FxTrace(txn.original_currency),
    )
    return PipelineLine(link, sign_of(txn.amount_minor), kind, "joint")


def _part(part: AllocationDraft) -> dict[str, object]:
    """Copy a draft into the preview document.

    Returns:
        The stored part.
    """
    item: dict[str, object] = {}
    item["amount_minor"] = part.amount_minor
    item["scope_code"] = part.scope_code
    item["category_code"] = part.category_code
    item["source"] = part.source.value
    item["subcategory_code"] = "" if part.subcategory_code is None else part.subcategory_code
    return item
