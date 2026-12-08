"""Rule history. Restoring a revision appends a new version."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.refresh import queue_open_batches
from moneta.ledger.outcome import Outcome
from moneta.models import Rule, RuleRevision
from moneta.rules.actor import Actor
from moneta.rules.bodies import RestoreBody
from moneta.rules.document import lock_ruleset, view
from moneta.rules.record import bump


def list_revisions(db: DbSession, rule_id: UUID) -> Outcome:
    """Return the snapshots in version order, with the fields that changed.

    Returns:
        The history, or a refusal.
    """
    if db.get(Rule, rule_id) is None:
        return Outcome(404, "not_found", {})
    stmt = (
        select(RuleRevision).where(RuleRevision.rule_id == rule_id).order_by(RuleRevision.version)
    )
    rows = list(db.scalars(stmt))
    items: list[dict[str, object]] = []
    previous: dict[str, object] | None = None
    for row in rows:
        items.append(_item(row, previous))
        previous = row.snapshot
    return Outcome(200, None, {"items": items})


def restore_revision(db: DbSession, actor: Actor, rule_id: UUID, body: RestoreBody) -> Outcome:
    """Copy an old snapshot forward. The old row stays where it is.

    Returns:
        The rule, or a refusal.
    """
    lock_ruleset(db)
    rule = db.get(Rule, rule_id)
    if rule is None:
        return Outcome(404, "not_found", {})
    stmt = select(RuleRevision).where(
        RuleRevision.rule_id == rule_id,
        RuleRevision.version == body.version,
    )
    found = db.scalars(stmt).first()
    if found is None:
        return Outcome(404, "not_found", {})
    _apply(rule, found.snapshot)
    note = body.change_note if body.change_note is not None else "restore"
    bump(db, rule, actor, note, "restore")
    queue_open_batches(db, actor.now)
    return Outcome(200, None, view(db, rule))


def _item(row: RuleRevision, previous: dict[str, object] | None) -> dict[str, object]:
    """Copy one revision.

    Returns:
        The revision JSON.
    """
    body: dict[str, object] = {}
    body["version"] = row.version
    body["changed_by"] = str(row.changed_by)
    body["changed_at"] = _when(row.changed_at)
    body["change_note"] = row.change_note
    body["changed_fields"] = _diff(previous, row.snapshot)
    body["snapshot"] = row.snapshot
    return body


def _diff(previous: dict[str, object] | None, current: dict[str, object]) -> list[str]:
    """Name the fields whose values differ.

    Returns:
        The field names.
    """
    if previous is None:
        return sorted(current)
    names: list[str] = []
    for key in sorted(set(previous) | set(current)):
        left = previous.get(key)
        right = current.get(key)
        if left != right:
            names.append(key)
    return names


def _apply(rule: Rule, snap: dict[str, object]) -> None:
    """Copy a snapshot onto the live rule."""
    name = _text(snap, "name")
    if name is not None:
        rule.name = name
    rule.description = _text(snap, "description")
    rule.group_id = _uuid(snap, "group_id")
    rule.priority = _int(snap, "priority")
    enabled = snap.get("enabled", True)
    rule.enabled = enabled if isinstance(enabled, bool) else True
    match = _mapping(snap, "match")
    action = _mapping(snap, "action")
    if match is not None:
        rule.match = match
    if action is not None:
        rule.action = action
    origin = _text(snap, "origin")
    if origin is not None:
        rule.origin = origin
    rule.archived_at = _archived(snap)


def _mapping(snap: dict[str, object], key: str) -> dict[str, object] | None:
    """Read an object field.

    Returns:
        The object, or None.
    """
    value = snap.get(key)
    if not isinstance(value, dict):
        return None
    copied: dict[str, object] = {}
    for item_key, item in value.items():
        if isinstance(item_key, str):
            copied[item_key] = item
    return copied


def _text(snap: dict[str, object], key: str) -> str | None:
    """Read a string field.

    Returns:
        The string, or None.
    """
    if key not in snap:
        return None
    value = snap[key]
    if isinstance(value, str):
        return value
    return None


def _uuid(snap: dict[str, object], key: str) -> UUID | None:
    """Read a UUID field.

    Returns:
        The id, or None.
    """
    text = _text(snap, key)
    if text is None:
        return None
    return UUID(text)


def _int(snap: dict[str, object], key: str) -> int | None:
    """Read an integer field.

    Returns:
        The integer, or None.
    """
    if key not in snap:
        return None
    value = snap[key]
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _archived(snap: dict[str, object]) -> datetime | None:
    """Read the archive time.

    Returns:
        The time, or None when the snapshot was active.
    """
    text = _text(snap, "archived_at")
    if text is None:
        return None
    return datetime.fromisoformat(text)


def _when(value: datetime) -> str:
    """Format a change time.

    Returns:
        The ISO time.
    """
    return value.isoformat()
