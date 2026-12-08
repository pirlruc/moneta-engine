"""Why a registered line looks the way it does. Reading it does not write."""

from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.memory import current
from moneta.ledger.outcome import Outcome
from moneta.models import Account, Allocation, Rule, Txn, TxnLink
from moneta.rules.check import action_json
from moneta.rules.explain_history import history_of, inactive_higher
from moneta.rules.facts import sign_of, txn_line
from moneta.rules.sources import compile_active
from moneta.staging.stage import scope_code
from moneta_classify.link_model import FxTrace, LineKey, LinkLine
from moneta_classify.model import score_model
from moneta_classify.pipeline_rows import as_sample
from moneta_classify.pipeline_types import PipelineLine
from moneta_classify.rule_eval import RuleResult, evaluate
from moneta_contracts.enums import TxnType


def explain_txn(db: DbSession, txn_id: UUID) -> Outcome:
    """The pipeline facts for one registered line.

    Returns:
        The trace, or a missing line.
    """
    txn = db.get(Txn, txn_id)
    if txn is None:
        return Outcome(404, "not_found", {})
    account = db.get(Account, txn.account_id)
    kind = "checking" if account is None else account.kind
    scope = "" if account is None else scope_code(db, account)
    result = evaluate(compile_active(db), txn_line(txn, kind), explain=True)
    links = _links(db, txn_id)
    parts = list(db.scalars(select(Allocation).where(Allocation.txn_id == txn_id)))
    stale, produced = _stale(db, parts, result)
    body: dict[str, object] = {
        "step": _step(links, result),
        "linker": None if not links else links[0].link_type,
        "rule": _rule(result),
        "inactive_higher": inactive_higher(db, txn, kind),
        "history": history_of(db, txn),
        "model": _model(txn, kind, scope),
        "stale_rule_version": stale,
        "current": produced,
    }
    return Outcome(200, None, body)


def _links(db: DbSession, txn_id: UUID) -> list[TxnLink]:
    """Links that touch this line.

    Returns:
        The links. A linker wins over a rule.
    """
    stmt = select(TxnLink).where(or_(TxnLink.from_txn_id == txn_id, TxnLink.to_txn_id == txn_id))
    return list(db.scalars(stmt))


def _step(links: list[TxnLink], result: RuleResult) -> str:
    """Which step the explanation leads with.

    Returns:
        `linker` when a link exists, otherwise the rule step or none.
    """
    if links:
        return "linker"
    if result.decided_by is not None:
        return "rule"
    return "none"


def _rule(result: RuleResult) -> dict[str, object] | None:
    """The deciding rule and the leaf trace.

    Returns:
        The rule block, or None when no rule decided.
    """
    if result.decided_by is None:
        return None
    trace = result.trace or ()
    leaves: list[dict[str, object]] = []
    for item in trace:
        leaves.append(
            {"rule_id": item.rule_id, "matched": item.matched, "failed": list(item.failed)}
        )
    return {
        "id": result.decided_by,
        "version": result.version,
        "tag_rules": list(result.tag_rules),
        "tags": list(result.tags),
        "trace": leaves,
    }


def _stale(
    db: DbSession,
    parts: list[Allocation],
    result: RuleResult,
) -> tuple[bool, dict[str, object] | None]:
    """Whether a part cites an older version of its rule.

    Returns:
        The flag and what the current rules would produce.
    """
    stale = False
    for part in parts:
        if part.rule_id is None or part.rule_version is None:
            continue
        rule = db.get(Rule, part.rule_id)
        if rule is not None and rule.version != part.rule_version:
            stale = True
    produced = None if result.action is None else action_json(result.action)
    return stale, produced


def _model(txn: Txn, kind: str, scope: str) -> dict[str, object] | None:
    """The loaded model's top classes. An absent model scores nothing.

    Returns:
        Scope and category ranks, or None.
    """
    model = current()
    if model is None:
        return None
    sign = sign_of(txn.amount_minor)
    link = LinkLine(
        str(txn.id),
        LineKey(str(txn.account_id), txn.merchant_key),
        txn.value_date,
        txn.description_norm,
        TxnType(txn.txn_type),
        txn.amount_minor,
        FxTrace(txn.original_currency),
    )
    scored = score_model(model, (as_sample(PipelineLine(link, sign, kind, scope)),))
    if not scored:
        return None
    head = scored[0]
    return {
        "scopes": [[name, str(prob)] for name, prob in head.scope.ranked[:3]],
        "labels": [[name, str(prob)] for name, prob in head.label.ranked[:3]],
    }
