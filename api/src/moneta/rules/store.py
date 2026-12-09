"""Create, edit, archive, and copy a rule. Nothing here registers a line."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.refresh import queue_open_batches
from moneta.ledger.outcome import Outcome
from moneta.models import Rule, RuleGroup, RuleStat
from moneta.rules.actor import Actor
from moneta.rules.bodies import RuleBody, RulePatch
from moneta.rules.check import action_json, checked_action, checked_match
from moneta.rules.document import lock_ruleset, view
from moneta.rules.persist import rejected
from moneta.rules.record import bump, open_revision

_STEP = 10


def create_rule(db: DbSession, actor: Actor, body: RuleBody, origin: str = "manual") -> Outcome:
    """Insert a rule at the chosen priority, or last.

    Returns:
        The rule, or a refusal.
    """
    lock_ruleset(db)
    built = _build(db, body.match, body.action)
    if isinstance(built, Outcome):
        return built
    match, action = built
    if body.group_id is not None and db.get(RuleGroup, body.group_id) is None:
        return Outcome(422, "rule_reference_invalid", {})
    priority = _priority(db, body.priority)
    if isinstance(priority, Outcome):
        return priority
    row = _new(actor, body, match, action, priority)
    row.origin = origin
    db.add(row)
    if rejected(db):
        return Outcome(409, "conflict", {})
    db.add(RuleStat(rule_id=row.id))
    open_revision(db, row, actor, body.change_note, "create")
    queue_open_batches(db, actor.now)
    return Outcome(201, None, view(db, row))


def update_rule(
    db: DbSession, actor: Actor, rule_id: UUID, body: RulePatch, version: int
) -> Outcome:
    """Replace the fields the patch names when `version` is current.

    Returns:
        The rule, or a refusal.
    """
    lock_ruleset(db)
    row = db.get(Rule, rule_id)
    if row is None:
        return Outcome(404, "not_found", {})
    if row.version != version:
        return Outcome(412, "rule_version_conflict", view(db, row))
    refusal = _apply(db, row, body)
    if refusal is not None:
        return refusal
    if rejected(db):
        return Outcome(409, "conflict", {})
    bump(db, row, actor, body.change_note, "update")
    queue_open_batches(db, actor.now)
    return Outcome(200, None, view(db, row))


def archive_rule(db: DbSession, actor: Actor, rule_id: UUID) -> Outcome:
    """Archive a rule and clear its priority. History keeps the id.

    Returns:
        The rule, or a refusal.
    """
    return _end(db, actor, rule_id, archived=True)


def restore_rule(db: DbSession, actor: Actor, rule_id: UUID) -> Outcome:
    """Put an archived rule back, last in the order.

    Returns:
        The rule, or a refusal.
    """
    return _end(db, actor, rule_id, archived=False)


def duplicate_rule(db: DbSession, actor: Actor, rule_id: UUID) -> Outcome:
    """Copy a rule under a new name. The copy does not register a line.

    Returns:
        The copy, or a refusal.
    """
    lock_ruleset(db)
    source = db.get(Rule, rule_id)
    if source is None:
        return Outcome(404, "not_found", {})
    name = _copy_name(db, source.name)
    if name is None:
        return Outcome(409, "conflict", {})
    priority = _last(db)
    row = Rule(
        group_id=source.group_id,
        name=name,
        description=source.description,
        priority=priority,
        enabled=source.enabled,
        match=source.match,
        action=source.action,
        origin="manual",
        version=1,
        created_by=actor.user_id,
        updated_by=actor.user_id,
        created_at=actor.now,
        updated_at=actor.now,
    )
    db.add(row)
    if rejected(db):
        return Outcome(409, "conflict", {})
    db.add(RuleStat(rule_id=row.id))
    open_revision(db, row, actor, "duplicate", "create")
    queue_open_batches(db, actor.now)
    return Outcome(201, None, view(db, row))


def _end(db: DbSession, actor: Actor, rule_id: UUID, *, archived: bool) -> Outcome:
    """Archive or restore one rule.

    Returns:
        The rule, or a refusal.
    """
    lock_ruleset(db)
    row = db.get(Rule, rule_id)
    if row is None:
        return Outcome(404, "not_found", {})
    if archived and row.archived_at is not None:
        return Outcome(409, "conflict", {})
    if not archived and row.archived_at is None:
        return Outcome(409, "conflict", {})
    if archived:
        row.priority = None
        row.archived_at = actor.now
        note = "archive"
    else:
        priority = _last(db)
        row.priority = priority
        row.archived_at = None
        note = "restore"
    bump(db, row, actor, note, note)
    queue_open_batches(db, actor.now)
    return Outcome(200, None, view(db, row))


def _build(
    db: DbSession,
    match: dict[str, object],
    action: dict[str, object],
) -> tuple[dict[str, object], dict[str, object]] | Outcome:
    """Validate a match and an action.

    Returns:
        The stored objects, or a refusal.
    """
    tree, code, errors = checked_match(match)
    if tree is None or code is not None:
        return Outcome(422, code or "rule_invalid", {"errors": errors})
    parsed, action_code = checked_action(db, action)
    if parsed is None or action_code is not None:
        return Outcome(422, action_code or "rule_invalid", {})
    return tree, action_json(parsed)


def _apply(db: DbSession, row: Rule, body: RulePatch) -> Outcome | None:
    """Copy a patch onto the row.

    Returns:
        A refusal, or None.
    """
    refusal = _replace(db, row, body)
    if refusal is not None:
        return refusal
    return _refs(db, row, body)


def _replace(db: DbSession, row: Rule, body: RulePatch) -> Outcome | None:
    """Replace the match or the action when the patch names one.

    Returns:
        A refusal, or None.
    """
    if body.match is None and body.action is None:
        return None
    match = row.match if body.match is None else body.match
    action = row.action if body.action is None else body.action
    built = _build(db, match, action)
    if isinstance(built, Outcome):
        return built
    row.match, row.action = built
    return None


def _refs(db: DbSession, row: Rule, body: RulePatch) -> Outcome | None:
    """Refuse a missing group or a taken priority, then copy the scalars.

    Returns:
        A refusal, or None.
    """
    if body.group_id is not None and db.get(RuleGroup, body.group_id) is None:
        return Outcome(422, "rule_reference_invalid", {})
    if body.priority is not None and not _free(db, body.priority, row.id):
        return Outcome(409, "conflict", {})
    _fields(row, body)
    return None


def _fields(row: Rule, body: RulePatch) -> None:
    """Copy the scalar fields."""
    if body.name is not None:
        row.name = body.name.strip()
    if body.description is not None:
        row.description = body.description
    if body.clear_group:
        row.group_id = None
    elif body.group_id is not None:
        row.group_id = body.group_id
    if body.enabled is not None:
        row.enabled = body.enabled
    if body.priority is not None:
        row.priority = body.priority


def _new(
    actor: Actor,
    body: RuleBody,
    match: dict[str, object],
    action: dict[str, object],
    priority: int,
) -> Rule:
    """Build an unsaved rule.

    Returns:
        The rule.
    """
    return Rule(
        group_id=body.group_id,
        name=body.name.strip(),
        description=body.description,
        priority=priority,
        enabled=body.enabled,
        match=match,
        action=action,
        origin="manual",
        version=1,
        created_by=actor.user_id,
        updated_by=actor.user_id,
        created_at=actor.now,
        updated_at=actor.now,
    )


def _priority(db: DbSession, chosen: int | None) -> int | Outcome:
    """Use the requested priority when it is free.

    Returns:
        The priority, or a conflict.
    """
    if chosen is None:
        return _last(db)
    if chosen < 1 or not _free(db, chosen, None):
        return Outcome(409, "conflict", {})
    return chosen


def _free(db: DbSession, priority: int, rule_id: UUID | None) -> bool:
    """Return whether no other rule holds this priority."""
    stmt = select(Rule.id).where(Rule.priority == priority)
    if rule_id is not None:
        stmt = stmt.where(Rule.id != rule_id)
    return db.scalars(stmt).first() is None


def _last(db: DbSession) -> int:
    """The priority after the current last rule.

    Returns:
        The next priority.
    """
    current = db.scalar(select(func.max(Rule.priority)))
    if not isinstance(current, int):
        return _STEP
    return current + _STEP


def _copy_name(db: DbSession, name: str) -> str | None:
    """A name that is not already in use.

    Returns:
        The name, or None after twenty tries.
    """
    candidate = f"{name} copy"
    for count in range(2, 22):
        if db.scalars(select(Rule.id).where(Rule.name == candidate)).first() is None:
            return candidate[:120]
        candidate = f"{name} copy {count}"
    return None
