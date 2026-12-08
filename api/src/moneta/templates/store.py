"""Save, rename, and delete a split template. Nothing here registers a line."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from moneta.ledger.outcome import Outcome
from moneta.models import SplitTemplate
from moneta.rules.actor import Actor
from moneta.rules.guard import hold, rules_for_template
from moneta.templates.bodies import TemplateBody, TemplatePatch
from moneta.templates.check import ready
from moneta.templates.dump import part_json


def create_template(db: DbSession, body: TemplateBody) -> Outcome:
    """Store a template when its parts can be allocated.

    Returns:
        The template, or a refusal.
    """
    code = ready(db, body.parts)
    if code is not None:
        return Outcome(422, code, {})
    name = _name(body.name)
    if name is None:
        return Outcome(422, "invalid_body", {})
    row = SplitTemplate(name=name, parts=[part_json(part) for part in body.parts])
    db.add(row)
    if _flush(db):
        return Outcome(409, "conflict", {})
    return Outcome(201, None, view(row))


def update_template(db: DbSession, template_id: UUID, body: TemplatePatch) -> Outcome:
    """Rename a template or replace its parts.

    Returns:
        The template, or a refusal.
    """
    row = db.get(SplitTemplate, template_id)
    if row is None:
        return Outcome(404, "not_found", {})
    code = _apply(db, row, body)
    if code is not None:
        return Outcome(422, code, {})
    if _flush(db):
        return Outcome(409, "conflict", {})
    return Outcome(200, None, view(row))


def delete_template(db: DbSession, template_id: UUID, actor: Actor, *, disable: bool) -> Outcome:
    """Remove a template. An active rule that names it blocks the delete.

    Returns:
        An empty success, or a refusal.
    """
    row = db.get(SplitTemplate, template_id)
    if row is None:
        return Outcome(404, "not_found", {})
    blocked = hold(db, rules_for_template(db, template_id), actor, disable=disable)
    if blocked is not None:
        return blocked
    db.delete(row)
    return Outcome(204, None, {})


def page(db: DbSession, parsed: UUID | None, limit: int) -> list[SplitTemplate]:
    """Return one extra row so the page can name its cursor.

    Returns:
        The template rows.
    """
    stmt = select(SplitTemplate).order_by(SplitTemplate.id)
    if parsed is not None:
        stmt = stmt.where(SplitTemplate.id > parsed)
    return list(db.scalars(stmt.limit(limit + 1)))


def view(row: SplitTemplate) -> dict[str, object]:
    """Copy a template.

    Returns:
        The template JSON.
    """
    return {"id": str(row.id), "name": row.name, "parts": list(row.parts)}


def _apply(db: DbSession, row: SplitTemplate, body: TemplatePatch) -> str | None:
    """Write the fields the patch names.

    Returns:
        A problem code, or None.
    """
    if body.parts is not None:
        code = ready(db, body.parts)
        if code is not None:
            return code
        row.parts = [part_json(part) for part in body.parts]
    if body.name is None:
        return None
    name = _name(body.name)
    if name is None:
        return "invalid_body"
    row.name = name
    return None


def _name(raw: str) -> str | None:
    """Strip a name.

    Returns:
        The name, or None when it is blank.
    """
    name = raw.strip()
    if not name:
        return None
    return name


def _flush(db: DbSession) -> bool:
    """Flush, treating a duplicate name as a conflict.

    Returns:
        Whether the name is already in use.
    """
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return True
    return False
