"""Try a rule before saving it. These routes do not register a line."""

from collections.abc import Callable
from uuid import UUID

from fastapi import FastAPI, Request
from sqlalchemy.orm import Session as DbSession
from starlette.responses import JSONResponse, Response

from moneta.errors import finish, problem
from moneta.http import Clock, Opener, commit, require_user
from moneta.ledger.outcome import Outcome
from moneta.rules.probe import prefill, test_draft, validate_draft
from moneta.rules.probe_bodies import DraftBody, TestBody
from moneta.settings import Settings

_TITLES = {
    "not_found": "Not found.",
    "rule_invalid": "The rule is invalid.",
    "invalid_regex": "The pattern is invalid.",
    "rule_reference_invalid": "The rule names an unknown code.",
    "invalid_body": "The body is invalid.",
    "conflict": "That value is already in use.",
}

_Read = Callable[[DbSession], Outcome]


def add_rule_probe_routes(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register validate, test, and from-transaction. None of them saves a rule."""

    @app.post("/api/v1/rules:validate")
    def validate(body: DraftBody, request: Request) -> Response:
        """Check an unsaved rule. Nothing is written.

        Returns:
            Whether the draft is valid.
        """
        return _read(
            request,
            settings,
            open_db,
            now,
            lambda db: validate_draft(db, body.match, body.action),
        )

    @app.post("/api/v1/rules:test")
    def test(body: TestBody, request: Request) -> Response:
        """Score an unsaved rule. Nothing is written.

        Returns:
            The counts or the synthetic trace.
        """
        return _read(request, settings, open_db, now, lambda db: test_draft(db, body, now().date()))

    @app.post("/api/v1/rules/from-transaction/{item_id}")
    def from_transaction(item_id: UUID, request: Request) -> Response:
        """Prefill a rule from a line or a staged row. The rule is not saved.

        Returns:
            The match and action.
        """
        return _read(request, settings, open_db, now, lambda db: prefill(db, item_id))


def _read(
    request: Request,
    settings: Settings,
    open_db: Opener,
    now: Clock,
    action: _Read,
) -> Response:
    """Run a read. A refusal rolls back.

    Returns:
        The JSON result, or a problem response.
    """
    signed = require_user(request, open_db, settings, now)
    if isinstance(signed, JSONResponse):
        return signed
    with open_db() as db:
        return _sent(db, action(db))


def _sent(db: DbSession, outcome: Outcome) -> Response:
    """Commit a success.

    Returns:
        The response.
    """
    if outcome.code is not None:
        db.rollback()
        return _refused(outcome)
    if commit(db) is not None:
        return problem(409, "conflict", _TITLES["conflict"])
    return finish(JSONResponse(outcome.body, status_code=outcome.status))


def _refused(outcome: Outcome) -> JSONResponse:
    """A problem, including pointer errors when the draft is invalid.

    Returns:
        The problem response.
    """
    code = outcome.code or "conflict"
    payload: dict[str, object] = {"type": "about:blank", "code": code}
    payload["status"] = outcome.status
    payload["title"] = _TITLES.get(code, "The request was refused.")
    errors = outcome.body.get("errors")
    if isinstance(errors, list):
        payload["errors"] = errors
    return finish(
        JSONResponse(payload, status_code=outcome.status, media_type="application/problem+json")
    )
