"""History and inactive rules for one explanation. Nothing is written."""

from sqlalchemy import or_, select
from sqlalchemy.orm import Session as DbSession

from moneta.models import Rule, Txn
from moneta.pipeline.past import history
from moneta.pipeline.subjects import Owner, Subject
from moneta.rules.check import parsed_action
from moneta.rules.facts import link_line, sign_of, txn_line
from moneta_classify.evaluate import months_before
from moneta_classify.history import match_history
from moneta_classify.history_types import HistoryQuery
from moneta_classify.link_model import FxTrace
from moneta_classify.rule_eval import SourceRule, compile_ruleset, evaluate
from moneta_classify.rule_line import RuleLine
from moneta_contracts.errors import ContractInvalid

_MONTHS = 24


def history_of(db: DbSession, txn: Txn, owner: Owner) -> dict[str, object] | None:
    """How many confirmed lines of this merchant would vote, read as the pipeline reads them.

    Returns:
        The count and share, or None when history is too thin.
    """
    subject = Subject(link_line(txn, FxTrace(txn.original_currency)), owner)
    sign = sign_of(txn.amount_minor)
    since = months_before(txn.value_date, _MONTHS)
    query = HistoryQuery(txn.merchant_key, sign, txn.amount_minor, since, str(txn.id))
    hit = match_history(query, history(db, [subject]).past)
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
