"""Rule groups. A group can be switched off without changing priority."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.ledger.outcome import Outcome
from moneta.models import RuleGroup
from moneta.rules.bodies import GroupBody, GroupPatch
from moneta.rules.document import lock_ruleset
from moneta.rules.persist import rejected


def create_group(db: DbSession, body: GroupBody) -> Outcome:
    """Save a group.

    Returns:
        The group, or a conflict.
    """
    lock_ruleset(db)
    row = RuleGroup(
        name=body.name.strip(),
        description=body.description,
        sort=body.sort,
        enabled=body.enabled,
    )
    db.add(row)
    if rejected(db):
        return Outcome(409, "conflict", {})
    return Outcome(201, None, view(row))


def update_group(db: DbSession, group_id: UUID, body: GroupPatch) -> Outcome:
    """Rename a group or change its switch.

    Returns:
        The group, or a refusal.
    """
    lock_ruleset(db)
    row = db.get(RuleGroup, group_id)
    if row is None:
        return Outcome(404, "not_found", {})
    if body.name is not None:
        row.name = body.name.strip()
    if body.description is not None:
        row.description = body.description
    if body.sort is not None:
        row.sort = body.sort
    if body.enabled is not None:
        row.enabled = body.enabled
    if rejected(db):
        return Outcome(409, "conflict", {})
    return Outcome(200, None, view(row))


def page(db: DbSession, parsed: UUID | None, limit: int) -> list[RuleGroup]:
    """Return one extra group so the page can name its cursor.

    Returns:
        The groups.
    """
    stmt = select(RuleGroup).order_by(RuleGroup.id)
    if parsed is not None:
        stmt = stmt.where(RuleGroup.id > parsed)
    return list(db.scalars(stmt.limit(limit + 1)))


def view(row: RuleGroup) -> dict[str, object]:
    """Copy a group.

    Returns:
        The group JSON.
    """
    body: dict[str, object] = {}
    body["id"] = str(row.id)
    body["name"] = row.name
    body["description"] = row.description
    body["sort"] = row.sort
    body["enabled"] = row.enabled
    return body
