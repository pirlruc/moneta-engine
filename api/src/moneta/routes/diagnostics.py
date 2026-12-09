"""Lint, suggestions, and rule portability. None of these register a line."""

from collections.abc import Callable
from datetime import timedelta
from typing import Annotated
from urllib.parse import parse_qsl
from uuid import UUID

from fastapi import FastAPI, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from starlette.responses import JSONResponse, Response

from moneta.errors import finish, problem
from moneta.http import Bound, Clock, Opener, next_cursor, parse_cursor, require_user
from moneta.http import commit as commit_db
from moneta.jobs.queue import enqueue
from moneta.ledger.outcome import Outcome
from moneta.models import RuleLint, RuleSuggestion
from moneta.rules.actor import Actor
from moneta.rules.document import ruleset_version
from moneta.rules.export_doc import export_document
from moneta.rules.import_doc import ImportBody, import_document
from moneta.settings import Settings

_Change = Callable[[DbSession, Actor], Outcome]
_Page = Callable[[DbSession, Actor, UUID | None, int, dict[str, str]], Outcome]

_TITLES = {
    "not_found": "Not found.",
    "conflict": "That suggestion is not open.",
    "rule_invalid": "The document is invalid.",
    "invalid_regex": "The pattern is invalid.",
    "rule_reference_invalid": "The document names an unknown code.",
    "invalid_cursor": "The cursor is invalid.",
    "invalid_body": "The body is invalid.",
}


class DismissBody(BaseModel):
    """Close a suggestion, or hide it until a date."""

    model_config = ConfigDict(extra="forbid")

    snooze_days: Annotated[int, Field(ge=1, le=365)] | None = None


def add_diagnostic_routes(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register lint, suggestions, export, and import."""
    bound_settings = settings

    @app.get("/api/v1/rules:lint")
    def lint_page(request: Request) -> Response:
        """List stored findings.

        Returns:
            One page.
        """
        return _page(Bound(request, open_db, bound_settings, now), _lint)

    @app.post("/api/v1/rules:lint", status_code=202)
    def lint_now(request: Request) -> Response:
        """Queue a lint pass now.

        Returns:
            The job.
        """
        return _run(Bound(request, open_db, bound_settings, now), _queue)

    @app.get("/api/v1/rule-suggestions")
    def suggestions(request: Request) -> Response:
        """List open suggestions.

        Returns:
            One page.
        """
        return _page(Bound(request, open_db, bound_settings, now), _suggest)

    @app.post("/api/v1/rule-suggestions/{suggestion_id}:accept")
    def accept(suggestion_id: UUID, request: Request) -> Response:
        """Return the prefilled draft. The rule is not saved.

        Returns:
            The draft.
        """
        bound = Bound(request, open_db, bound_settings, now)
        return _run(bound, lambda db, _actor: _accept(db, suggestion_id))

    @app.post("/api/v1/rule-suggestions/{suggestion_id}:dismiss")
    def dismiss(suggestion_id: UUID, body: DismissBody, request: Request) -> Response:
        """Hide a suggestion. Nothing is registered.

        Returns:
            The new status.
        """
        bound = Bound(request, open_db, bound_settings, now)
        return _run(bound, lambda db, actor: _dismiss(db, actor, suggestion_id, body))

    @app.get("/api/v1/rules:export")
    def exported(request: Request) -> Response:
        """Copy the ruleset. The file holds merchant names.

        Returns:
            The document.
        """
        bound = Bound(request, open_db, bound_settings, now)
        return _run(bound, lambda db, actor: Outcome(200, None, export_document(db, actor.now)))

    @app.post("/api/v1/rules:import")
    def imported(body: ImportBody, request: Request) -> Response:
        """Preview or apply a document. Apply writes every accepted row or none.

        Returns:
            The plan.
        """
        bound = Bound(request, open_db, bound_settings, now)
        return _run(bound, lambda db, actor: import_document(db, actor, body))


def _queue(db: DbSession, actor: Actor) -> Outcome:
    """Queue a manual lint.

    Returns:
        The job id.
    """
    payload: dict[str, object] = {"reason": "now", "ruleset_version": ruleset_version(db)}
    job = enqueue(db, "lint_rules", payload, actor.now)
    return Outcome(202, None, {"job_id": str(job.id)})


def _accept(db: DbSession, suggestion_id: UUID) -> Outcome:
    """Mark a suggestion accepted and return its draft.

    Returns:
        The draft, or a refusal.
    """
    row = db.get(RuleSuggestion, suggestion_id)
    if row is None:
        return Outcome(404, "not_found", {})
    if row.status != "open":
        return Outcome(409, "conflict", {})
    row.status = "accepted"
    return Outcome(200, None, row.proposed)


def _dismiss(db: DbSession, actor: Actor, suggestion_id: UUID, body: DismissBody) -> Outcome:
    """Dismiss or snooze one suggestion.

    Returns:
        The status.
    """
    row = db.get(RuleSuggestion, suggestion_id)
    if row is None:
        return Outcome(404, "not_found", {})
    if row.status != "open":
        return Outcome(409, "conflict", {})
    if body.snooze_days is None:
        row.status = "dismissed"
        row.snooze_until = None
    else:
        row.snooze_until = actor.now.date() + timedelta(days=body.snooze_days)
    until = None if row.snooze_until is None else row.snooze_until.isoformat()
    return Outcome(200, None, {"status": row.status, "snooze_until": until})


def _lint(
    db: DbSession, _actor: Actor, cursor: UUID | None, limit: int, _params: dict[str, str]
) -> Outcome:
    """One page of findings.

    Returns:
        The page.
    """
    stmt = select(RuleLint).order_by(RuleLint.id)
    if cursor is not None:
        stmt = stmt.where(RuleLint.id > cursor)
    rows = list(db.scalars(stmt.limit(limit + 1)))
    kept, nxt = next_cursor([row.id for row in rows], limit)
    items = [_lint_view(row) for row in rows[: len(kept)]]
    return Outcome(200, None, {"items": items, "next_cursor": nxt})


def _suggest(
    db: DbSession, _actor: Actor, cursor: UUID | None, limit: int, _params: dict[str, str]
) -> Outcome:
    """One page of open suggestions.

    Returns:
        The page.
    """
    stmt = select(RuleSuggestion).where(RuleSuggestion.status == "open").order_by(RuleSuggestion.id)
    if cursor is not None:
        stmt = stmt.where(RuleSuggestion.id > cursor)
    rows = list(db.scalars(stmt.limit(limit + 1)))
    kept, nxt = next_cursor([row.id for row in rows], limit)
    items = [_suggest_view(row) for row in rows[: len(kept)]]
    return Outcome(200, None, {"items": items, "next_cursor": nxt})


def _lint_view(row: RuleLint) -> dict[str, object]:
    """One finding.

    Returns:
        The JSON.
    """
    return {
        "id": str(row.id),
        "rule_id": str(row.rule_id),
        "code": row.code,
        "detail": row.detail,
        "ruleset_version": row.ruleset_version,
    }


def _suggest_view(row: RuleSuggestion) -> dict[str, object]:
    """One suggestion.

    Returns:
        The JSON. The merchant key is the household's own data.
    """
    until = None if row.snooze_until is None else row.snooze_until.isoformat()
    return {
        "id": str(row.id),
        "merchant_key": row.merchant_key,
        "sign": row.sign,
        "support": row.support,
        "share_bp": row.share_bp,
        "status": row.status,
        "snooze_until": until,
    }


def _page(bound: Bound, action: _Page) -> Response:
    """Return one page.

    Returns:
        The page, or a problem response.
    """
    query = bound.request.url.query
    params = dict(parse_qsl(query, keep_blank_values=True))
    cursor = params.get("cursor")
    parsed, error = parse_cursor(cursor)
    if error is not None:
        return problem(422, "invalid_cursor", _TITLES["invalid_cursor"])
    person = require_user(bound.request, bound.open_db, bound.settings, bound.now)
    if isinstance(person, JSONResponse):
        return person
    user_id = UUID(person.id)
    with bound.open_db() as db:
        outcome = action(db, Actor(user_id, bound.now()), parsed, _limit(params), params)
        return _sent(db, outcome)


def _run(bound: Bound, action: _Change) -> Response:
    """Run one change.

    Returns:
        The JSON result, or a problem response.
    """
    signed = require_user(bound.request, bound.open_db, bound.settings, bound.now)
    if isinstance(signed, JSONResponse):
        return signed
    user_id = UUID(signed.id)
    with bound.open_db() as db:
        outcome = action(db, Actor(user_id, bound.now()))
        return _sent(db, outcome)


def _sent(db: DbSession, outcome: Outcome) -> Response:
    """Commit a success. A refusal rolls back.

    Returns:
        The response.
    """
    code = outcome.code
    if code is not None:
        db.rollback()
        return problem(outcome.status, code, _TITLES.get(code, "The request failed."))
    failed = commit_db(db)
    if failed is not None:
        return problem(409, "conflict", _TITLES["conflict"])
    return finish(JSONResponse(outcome.body, status_code=outcome.status))


def _limit(params: dict[str, str]) -> int:
    """Read a page size.

    Returns:
        The page size, from 1 to 200.
    """
    raw = params.get("limit", "")
    if not raw.isdecimal():
        return 50
    return min(max(int(raw), 1), 200)
