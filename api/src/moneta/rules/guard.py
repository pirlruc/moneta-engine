"""Refuse a taxonomy change that an active rule still names."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from starlette.responses import JSONResponse

from moneta.errors import finish
from moneta.ledger.outcome import Outcome
from moneta.models import Rule
from moneta.rules.actor import Actor
from moneta.rules.record import bump


def rules_for_category(db: DbSession, code: str) -> list[Rule]:
    """Active rules whose classify action names this category.

    Returns:
        The rules.
    """
    return _named(db, {"category_code": code})


def rules_for_subcategory(db: DbSession, category_code: str, code: str) -> list[Rule]:
    """Active rules whose classify action names this subcategory.

    Returns:
        The rules.
    """
    return _named(db, {"category_code": category_code, "subcategory_code": code})


def rules_for_template(db: DbSession, template_id: UUID) -> list[Rule]:
    """Active rules whose split action names this template.

    Returns:
        The rules.
    """
    return _named(db, {"template_id": str(template_id)})


def as_response(outcome: Outcome) -> JSONResponse:
    """Render a taxonomy refusal. The body names the rules that still match.

    Returns:
        The problem response.
    """
    payload: dict[str, object] = {
        "type": "about:blank",
        "title": "A rule still uses this.",
        "status": outcome.status,
        "code": outcome.code,
        "rules": outcome.body["rules"],
    }
    return finish(
        JSONResponse(payload, status_code=outcome.status, media_type="application/problem+json")
    )


def hold(db: DbSession, rules: list[Rule], actor: Actor, *, disable: bool) -> Outcome | None:
    """Block the change, or disable the rules in this same transaction.

    Returns:
        A 409 outcome, or None when the caller may continue.
    """
    if not rules:
        return None
    if not disable:
        listed: list[dict[str, object]] = []
        for rule in rules:
            listed.append({"id": str(rule.id), "name": rule.name})
        return Outcome(409, "referenced_by_rules", {"rules": listed})
    for rule in rules:
        rule.enabled = False
        bump(db, rule, actor, "taxonomy", "update")
    return None


def rewrite_subcategory(
    db: DbSession,
    category_code: str,
    source_code: str,
    target_code: str,
    actor: Actor,
) -> None:
    """Point rules at the subcategory that survived a merge."""
    for rule in rules_for_subcategory(db, category_code, source_code):
        rule.action = _retarget(rule.action, source_code, target_code)
        bump(db, rule, actor, "merge", "update")


def _named(db: DbSession, payload: dict[str, object]) -> list[Rule]:
    """Active rules whose action contains this object.

    Returns:
        The rules.
    """
    stmt = select(Rule).where(Rule.archived_at.is_(None), Rule.action.contains(payload))
    return list(db.scalars(stmt))


def _retarget(action: dict[str, object], source_code: str, target_code: str) -> dict[str, object]:
    """Replace one subcategory code.

    Returns:
        A new action object.
    """
    copied: dict[str, object] = {}
    for key, value in action.items():
        copied[key] = target_code if key == "subcategory_code" and value == source_code else value
    return copied
