"""Reorder and bulk-edit rules. Priorities are rewritten in one transaction."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.refresh import queue_open_batches
from moneta.ledger.outcome import Outcome
from moneta.models import Rule, RuleGroup
from moneta.rules.actor import Actor
from moneta.rules.bodies import BulkBody, ReorderBody
from moneta.rules.document import lock_ruleset
from moneta.rules.record import bump

_STEP = 10


def reorder(db: DbSession, actor: Actor, body: ReorderBody) -> Outcome:
    """Rewrite priorities as 10, 20, 30… when the list is the active set.

    Returns:
        The count, or a refusal.
    """
    current = lock_ruleset(db)
    if current != body.ruleset_version:
        return Outcome(409, "ruleset_changed", {})
    active = list(db.scalars(select(Rule).where(Rule.archived_at.is_(None))))
    by_id = {row.id: row for row in active}
    if set(body.ordered_ids) != set(by_id):
        return Outcome(422, "rule_order_invalid", {})
    for index, rule_id in enumerate(body.ordered_ids):
        row = by_id[rule_id]
        row.priority = (index + 1) * _STEP
        bump(db, row, actor, "reorder", "reorder")
    queue_open_batches(db, actor.now)
    return Outcome(200, None, {"updated": len(body.ordered_ids)})


def bulk_edit(db: DbSession, actor: Actor, body: BulkBody) -> Outcome:
    """Apply one operation to every id, or write nothing.

    Returns:
        The count, or a refusal.
    """
    lock_ruleset(db)
    rows = _rows(db, body.ids)
    if isinstance(rows, Outcome):
        return rows
    refused = _ready(db, body, rows)
    if refused is not None:
        return refused
    for row in rows:
        _one(row, body, actor)
        bump(db, row, actor, body.op, body.op)
    queue_open_batches(db, actor.now)
    return Outcome(200, None, {"updated": len(rows)})


def _rows(db: DbSession, ids: list[UUID]) -> list[Rule] | Outcome:
    """Load every listed rule.

    Returns:
        The rules, or a 404.
    """
    rows: list[Rule] = []
    for rule_id in ids:
        row = db.get(Rule, rule_id)
        if row is None:
            return Outcome(404, "not_found", {})
        rows.append(row)
    return rows


def _ready(db: DbSession, body: BulkBody, rows: list[Rule]) -> Outcome | None:
    """Refuse a move without a group, or an archive of an archived rule.

    Returns:
        A refusal, or None.
    """
    if body.op == "move" and not _group(db, body):
        return Outcome(422, "rule_reference_invalid", {})
    if body.op == "archive" and any(row.archived_at is not None for row in rows):
        return Outcome(409, "conflict", {})
    return None


def _group(db: DbSession, body: BulkBody) -> bool:
    """Return whether the destination group exists."""
    if body.group_id is None:
        return False
    return db.get(RuleGroup, body.group_id) is not None


def _one(row: Rule, body: BulkBody, actor: Actor) -> None:
    """Apply one bulk operation to one rule."""
    if body.op == "enable":
        row.enabled = True
    elif body.op == "disable":
        row.enabled = False
    elif body.op == "move":
        row.group_id = body.group_id
    else:
        row.archived_at = actor.now
        row.priority = None
