"""Suggestion job. Accepting a suggestion does not create a rule."""

from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.observed import observed
from moneta.jobs.queue import enqueue
from moneta.models import RuleSuggestion
from moneta.rules.sources import compile_active
from moneta_classify.rule_facts import SuggestFacts, Suggestion
from moneta_classify.rule_suggest import suggest_rules

_KIND = "suggest_rules"
_YEAR = 366


def queue_suggest(db: DbSession, when: datetime, reason: str) -> None:
    """Queue one suggestion pass. The same reason stays one queued job."""
    payload: dict[str, object] = {"reason": reason}
    enqueue(db, _KIND, payload, when)


def run_suggest(db: DbSession, now: datetime) -> int:
    """Store a proposal for each merchant and sign that clears the floors.

    Returns:
        How many open rows were written. A dismissed pair is left alone.
    """
    as_of = now.date()
    facts = SuggestFacts(as_of - timedelta(days=_YEAR), as_of, _dismissed(db), _snoozed(db))
    lines = observed(db, facts.since)
    stored = 0
    for item in suggest_rules(compile_active(db), lines, facts):
        _upsert(db, item, now)
        stored += 1
    return stored


def draft_of(merchant: str, sign: str, structure: str) -> dict[str, object]:
    """The unsaved rule an accepted suggestion opens.

    Returns:
        The match and the first part. Several parts stay a classify of the first.
    """
    match: dict[str, object] = {
        "all": [
            {"field": "merchant", "op": "equals", "value": merchant},
            {"field": "sign", "op": "is", "value": sign},
        ]
    }
    return {
        "match": match,
        "action": _action(structure),
        "saved": False,
        "several_parts": "|" in structure,
    }


def _upsert(db: DbSession, item: Suggestion, now: datetime) -> None:
    """Update the open row, or insert one. A snooze date is kept."""
    row = _open(db, item.merchant_key, item.sign)
    proposed = draft_of(item.merchant_key, item.sign, item.structure_key)
    if row is None:
        db.add(_new(item, proposed, now))
        return
    row.proposed = proposed
    row.support = item.support
    row.share_bp = item.share_bp


def _new(item: Suggestion, proposed: dict[str, object], now: datetime) -> RuleSuggestion:
    """An open suggestion.

    Returns:
        The row.
    """
    return RuleSuggestion(
        merchant_key=item.merchant_key,
        sign=item.sign,
        proposed=proposed,
        support=item.support,
        share_bp=item.share_bp,
        status="open",
        created_at=now,
    )


def _open(db: DbSession, merchant: str, sign: str) -> RuleSuggestion | None:
    """The open suggestion for this pair.

    Returns:
        The row, or None.
    """
    stmt = select(RuleSuggestion).where(
        RuleSuggestion.merchant_key == merchant,
        RuleSuggestion.sign == sign,
        RuleSuggestion.status == "open",
    )
    return db.scalars(stmt).first()


def _dismissed(db: DbSession) -> frozenset[tuple[str, str]]:
    """Pairs the person closed for good.

    Returns:
        Merchant and sign.
    """
    stmt = select(RuleSuggestion).where(RuleSuggestion.status == "dismissed")
    return frozenset((row.merchant_key, row.sign) for row in db.scalars(stmt))


def _snoozed(db: DbSession) -> dict[tuple[str, str], date]:
    """Pairs whose snooze is still a date.

    Returns:
        The dates. The pure function compares them to `as_of`.
    """
    found: dict[tuple[str, str], date] = {}
    stmt = select(RuleSuggestion).where(RuleSuggestion.snooze_until.is_not(None))
    for row in db.scalars(stmt):
        if row.snooze_until is not None:
            found[(row.merchant_key, row.sign)] = row.snooze_until
    return found


def _action(structure: str) -> dict[str, object]:
    """A classify action from the first part of a structure key.

    Returns:
        The action.
    """
    first = structure.split("|", 1)[0]
    scope, category, sub = (first.split("/") + ["", ""])[:3]
    action: dict[str, object] = {
        "type": "classify",
        "scope_code": scope or "joint",
        "category_code": category or "varias",
        "tags": [],
    }
    if sub:
        action["subcategory_code"] = sub
    return action
