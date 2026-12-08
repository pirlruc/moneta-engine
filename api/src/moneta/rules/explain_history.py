"""History and inactive rules for one explanation. Nothing is written."""

from datetime import timedelta
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session as DbSession

from moneta.models import Allocation, Category, Rule, Scope, Txn
from moneta.rules.check import parsed_action
from moneta.rules.facts import sign_of, txn_line
from moneta_classify.history import match_history
from moneta_classify.history_types import HistoryQuery, PastLine, PastPart
from moneta_classify.rule_eval import SourceRule, compile_ruleset, evaluate
from moneta_classify.rule_line import RuleLine
from moneta_contracts.errors import ContractInvalid

_WINDOW = 366


def history_of(db: DbSession, txn: Txn) -> dict[str, object] | None:
    """How many confirmed lines of this merchant voted.

    Returns:
        The count and share, or None when history is too thin.
    """
    since = txn.value_date - timedelta(days=_WINDOW)
    sign = sign_of(txn.amount_minor)
    stmt = (
        select(Txn)
        .where(Txn.merchant_key == txn.merchant_key, Txn.id != txn.id, Txn.value_date >= since)
        .limit(50)
    )
    past = tuple(_past(db, row) for row in db.scalars(stmt))
    hit = match_history(HistoryQuery(txn.merchant_key, sign, txn.amount_minor, since), past)
    if hit is None:
        return None
    return {"count": hit.count, "share": str(hit.share)}


def inactive_higher(db: DbSession, txn: Txn, kind: str) -> list[dict[str, object]]:
    """Rules that are off and would still match this line.

    Returns:
        Id, name, and whether the rule is archived.
    """
    line = txn_line(txn, kind)
    stmt = select(Rule).where(or_(Rule.archived_at.is_not(None), Rule.enabled.is_(False)))
    found: list[dict[str, object]] = []
    for rule in db.scalars(stmt):
        if _matches(rule, line):
            found.append(_item(rule))
    return found


def _past(db: DbSession, txn: Txn) -> PastLine:
    """One confirmed line the history matcher can read.

    Returns:
        The merchant, sign, date, and parts.
    """
    scopes = {row.id: row.code for row in db.scalars(select(Scope))}
    labels = {row.id: row.code for row in db.scalars(select(Category))}
    stmt = select(Allocation).where(Allocation.txn_id == txn.id)
    parts = tuple(_part(row, scopes, labels) for row in db.scalars(stmt))
    return PastLine(txn.merchant_key, sign_of(txn.amount_minor), txn.value_date, parts)


def _part(row: Allocation, scopes: dict[UUID, str], labels: dict[UUID, str]) -> PastPart:
    """One confirmed part.

    Returns:
        The codes and the amount.
    """
    return PastPart(
        scopes.get(row.scope_id, ""),
        labels.get(row.category_id, ""),
        None,
        row.amount_minor,
    )


def _matches(rule: Rule, line: RuleLine) -> bool:
    """Return whether this rule would match on its own.

    Returns:
        True when it decides or adds a tag.
    """
    priority = 0 if rule.priority is None else rule.priority
    action = parsed_action(rule.action)
    if action is None:
        return False
    source = SourceRule(str(rule.id), priority, action, rule.match, rule.version, True)
    try:
        ruleset = compile_ruleset((source,))
    except ContractInvalid:
        return False
    scored = evaluate(ruleset, line, explain=True)
    return scored.decided_by == str(rule.id) or bool(scored.tags)


def _item(rule: Rule) -> dict[str, object]:
    """One inactive rule.

    Returns:
        The id, name, and archive flag.
    """
    return {"id": str(rule.id), "name": rule.name, "archived": rule.archived_at is not None}
