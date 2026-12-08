"""Revisions and the audit row for one rule change."""

from sqlalchemy.orm import Session as DbSession

from moneta.models import AuditLog, Rule, RuleRevision
from moneta.rules.actor import Actor


def snapshot(rule: Rule) -> dict[str, object]:
    """Copy the fields a later restore can apply.

    Returns:
        The revision snapshot.
    """
    body: dict[str, object] = {}
    body["name"] = rule.name
    body["description"] = rule.description
    body["group_id"] = None if rule.group_id is None else str(rule.group_id)
    body["priority"] = rule.priority
    body["enabled"] = rule.enabled
    body["match"] = rule.match
    body["action"] = rule.action
    body["origin"] = rule.origin
    when = rule.archived_at
    body["archived_at"] = None if when is None else when.isoformat()
    return body


def open_revision(db: DbSession, rule: Rule, actor: Actor, note: str | None, action: str) -> None:
    """Store the current snapshot. The version is already the one to keep."""
    _write(db, rule, actor, note, action)


def bump(db: DbSession, rule: Rule, actor: Actor, note: str | None, action: str) -> None:
    """Advance the version and store that snapshot."""
    rule.version += 1
    rule.updated_by = actor.user_id
    rule.updated_at = actor.now
    _write(db, rule, actor, note, action)


def _write(db: DbSession, rule: Rule, actor: Actor, note: str | None, action: str) -> None:
    """Insert the revision and the audit row."""
    db.add(
        RuleRevision(
            rule_id=rule.id,
            version=rule.version,
            snapshot=snapshot(rule),
            changed_by=actor.user_id,
            changed_at=actor.now,
            change_note=note,
        )
    )
    diff: dict[str, object] = {"version": rule.version, "note": note}
    db.add(
        AuditLog(
            at=actor.now,
            user_id=actor.user_id,
            entity="rule",
            entity_id=rule.id,
            action=action,
            diff=diff,
        )
    )
