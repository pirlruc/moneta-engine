"""Split templates. A preview proposes parts and does not register a line."""

from collections.abc import Callable
from uuid import UUID

from fastapi import FastAPI, Request
from sqlalchemy.orm import Session as DbSession
from starlette.responses import JSONResponse, Response

from moneta.errors import finish, problem
from moneta.http import Bound, Clock, Opener, commit, load_page, require_user
from moneta.ledger.outcome import Outcome
from moneta.rules.actor import Actor
from moneta.rules.guard import as_response
from moneta.settings import Settings
from moneta.templates.bodies import PreviewBody, TemplateBody, TemplatePatch
from moneta.templates.preview import preview_template
from moneta.templates.store import (
    create_template,
    delete_template,
    page,
    update_template,
    view,
)

_Action = Callable[[DbSession], Outcome]

_TITLES = {
    "not_found": "Not found.",
    "conflict": "That name is already in use.",
    "invalid_body": "The body is invalid.",
    "invalid_cursor": "The cursor is invalid.",
    "scope_required": "The scope is unknown.",
    "empty": "A template needs a part.",
    "two_remainders": "A template has at most one remainder.",
    "mixed_shares": "Use percents or ratios, not both.",
    "percent_sum": "Percents must cover the line when nothing is left over.",
    "fixed_exceeds": "Fixed parts are larger than the line.",
    "unallocated": "The parts leave an amount with no remainder.",
}


def add_template_routes(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the template routes."""
    _add_reads(app, settings, open_db, now)
    _add_writes(app, settings, open_db, now)


def _add_reads(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the list and preview routes."""

    @app.get("/api/v1/split-templates")
    def list_templates(request: Request, limit: int = 50, cursor: str | None = None) -> Response:
        """List saved splits.

        Returns:
            One page, or a problem response.
        """
        bound = Bound(request, open_db, settings, now)
        return load_page(bound, cursor, limit, page, view)

    @app.post("/api/v1/split-templates:preview")
    def post_preview(body: PreviewBody, request: Request) -> Response:
        """Apply a template to one amount. Nothing is registered.

        Returns:
            The proposed parts, or a problem response.
        """
        return _run(request, settings, open_db, now, lambda db: preview_template(db, body))


def _add_writes(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the create, update, and delete routes."""

    @app.post("/api/v1/split-templates", status_code=201)
    def post_template(body: TemplateBody, request: Request) -> Response:
        """Save a split. It does not register a line.

        Returns:
            The template, or a problem response.
        """
        return _run(request, settings, open_db, now, lambda db: create_template(db, body))

    @app.patch("/api/v1/split-templates/{template_id}")
    def patch_template(template_id: UUID, body: TemplatePatch, request: Request) -> Response:
        """Rename a template or replace its parts.

        Returns:
            The template, or a problem response.
        """
        return _run(
            request,
            settings,
            open_db,
            now,
            lambda db: update_template(db, template_id, body),
        )

    @app.delete("/api/v1/split-templates/{template_id}", status_code=204)
    def remove_template(
        template_id: UUID,
        request: Request,
        disable_rules: bool = False,
    ) -> Response:
        """Remove a saved split. A rule that names it can be disabled instead.

        Returns:
            An empty success, or a problem response.
        """
        signed = require_user(request, open_db, settings, now)
        if isinstance(signed, JSONResponse):
            return signed
        actor = Actor(UUID(signed.id), now())
        return _run(
            request,
            settings,
            open_db,
            now,
            lambda db: delete_template(db, template_id, actor, disable=disable_rules),
        )


def _run(
    request: Request,
    settings: Settings,
    open_db: Opener,
    now: Clock,
    action: _Action,
) -> Response:
    """Run one template change and commit it when it succeeded.

    Returns:
        The JSON result, or a problem response.
    """
    signed = require_user(request, open_db, settings, now)
    if isinstance(signed, JSONResponse):
        return signed
    with open_db() as db:
        outcome = action(db)
        return _done(db, outcome)


def _done(db: DbSession, outcome: Outcome) -> Response:
    """Commit a success. A refusal rolls the session back.

    Returns:
        The response.
    """
    if outcome.code == "referenced_by_rules":
        db.rollback()
        return as_response(outcome)
    if outcome.code is not None:
        db.rollback()
        code = outcome.code
        return problem(outcome.status, code, _TITLES.get(code, "The request was refused."))
    if commit(db) is not None:
        return problem(409, "conflict", _TITLES["conflict"])
    if outcome.status == 204:
        return finish(Response(status_code=204))
    return finish(JSONResponse(outcome.body, status_code=outcome.status))
