"""Why a registered line looks the way it does. Reading it does not write."""

from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session as DbSession

from moneta.ledger.outcome import Outcome
from moneta.models import Account, Allocation, ImportRow, Rule, Txn, TxnLink
from moneta.pipeline.subjects import owner_of
from moneta.rules.check import action_json
from moneta.rules.explain_history import history_of, inactive_higher
from moneta.rules.facts import txn_line
from moneta.rules.sources import compile_active
from moneta_classify.rule_eval import RuleResult, evaluate


def explain_txn(db: DbSession, txn_id: UUID) -> Outcome:
    """The pipeline facts for one registered line.

    Returns:
        The trace, or a missing line.
    """
    txn = db.get(Txn, txn_id)
    if txn is None:
        return Outcome(404, "not_found", {})
    account = db.get_one(Account, txn.account_id)
    result = evaluate(compile_active(db), txn_line(txn, account.kind), explain=True)
    links = _links(db, txn_id)
    parts = list(db.scalars(select(Allocation).where(Allocation.txn_id == txn_id)))
    stale, produced = _stale(db, parts, result)
    body: dict[str, object] = {
        "rule": _rule(result),
        "inactive_higher": inactive_higher(db, txn, account.kind),
        "stale_rule_version": stale,
        "current": produced,
    }
    return Outcome(200, None, body | _why(db, txn, account, links, result))


def _why(
    db: DbSession,
    txn: Txn,
    account: Account,
    links: list[TxnLink],
    result: RuleResult,
) -> dict[str, object]:
    """Say which step decided: what was stored with the line, or else rules and history.

    No model is run here. Only the worker has one.

    Returns:
        The step, the linker, the history, and the model.
    """
    row = db.scalars(select(ImportRow).where(ImportRow.txn_id == txn.id)).first()
    if row is not None and row.explanation:
        return _stored(row, row.explanation, links)
    history = history_of(db, txn, owner_of(db, account))
    linker = None if not links else links[0].link_type
    return {
        "step": _step(links, result, history),
        "linker": linker,
        "history": history,
        "model": None,
    }


def _stored(row: ImportRow, why: dict[str, object], links: list[TxnLink]) -> dict[str, object]:
    """Read what was stored when the line was proposed. A person's edit leads.

    Returns:
        The step, the linker, the history, and the model.
    """
    model = why.get("model")
    if isinstance(model, dict):
        model = {"version": why.get("model_version"), **model}
    return {
        "step": "manual" if row.edited else why.get("step"),
        "linker": links[0].link_type if links else why.get("linker"),
        "history": why.get("history"),
        "model": model,
    }


def _links(db: DbSession, txn_id: UUID) -> list[TxnLink]:
    """Links that touch this line.

    Returns:
        The links. A linker wins over a rule.
    """
    stmt = select(TxnLink).where(or_(TxnLink.from_txn_id == txn_id, TxnLink.to_txn_id == txn_id))
    return list(db.scalars(stmt))


def _step(
    links: list[TxnLink],
    result: RuleResult,
    history: dict[str, object] | None,
) -> str:
    """Which step the explanation leads with, for a line with nothing stored.

    Returns:
        `linker`, `rule`, `history`, or `none`.
    """
    if links:
        return "linker"
    if result.decided_by is not None:
        return "rule"
    return "none" if history is None else "history"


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
        leaves.append({
            "rule_id": item.rule_id,
            "matched": item.matched,
            "failed": list(item.failed),
        })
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
