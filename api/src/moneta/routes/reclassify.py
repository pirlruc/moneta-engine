"""Reclassify previews. Applying a preview is a job. It does not register a line."""

from collections.abc import Callable
from typing import Annotated
from urllib.parse import parse_qsl
from uuid import UUID

from fastapi import FastAPI, Header, Request
from sqlalchemy.orm import Session as DbSession
from starlette.responses import JSONResponse, Response

from moneta.errors import finish, problem
from moneta.http import Bound, Clock, Opener, parse_cursor, require_user
from moneta.http import commit as commit_db
from moneta.ledger.outcome import Outcome
from moneta.rules.actor import Actor
from moneta.runs.apply import queue_apply
from moneta.runs.bodies import ApplyBody, RunBody
from moneta.runs.preview import open_run
from moneta.runs.read import list_runs, read_items, read_run
from moneta.runs.revert import revert_run
from moneta.settings import Settings

_Action = Callable[[DbSession, Actor], Outcome]

_TITLES = {
    "not_found": "Not found.",
    "invalid_body": "The body is invalid.",
    "rule_invalid": "The rule is invalid.",
    "preview_stale": "The preview is out of date.",
    "attestation_mismatch": "The scope summary does not match.",
    "precondition_required": "If-Match is required.",
    "invalid_cursor": "The cursor is invalid.",
    "conflict": "The preview could not be saved.",
}


def add_reclassify_routes(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the reclassify preview routes."""

    @app.post("/api/v1/reclassify-runs", status_code=201)
    def preview(body: RunBody, request: Request) -> Response:
        """Store a preview. Registered lines are not changed.

        Returns:
            The preview.
        """
        bound = Bound(request, open_db, settings, now)
        return _run(bound, lambda db, actor: open_run(db, actor, body))

    @app.get("/api/v1/reclassify-runs")
    def listed(request: Request) -> Response:
        """List previews.

        Returns:
            One page.
        """
        return _page(Bound(request, open_db, settings, now), _list)

    @app.get("/api/v1/reclassify-runs/{run_id}")
    def one(run_id: UUID, request: Request) -> Response:
        """Return one preview.

        Returns:
            The preview.
        """
        bound = Bound(request, open_db, settings, now)
        return _run(bound, lambda db, _actor: read_run(db, run_id))

    @app.get("/api/v1/reclassify-runs/{run_id}/items")
    def items(run_id: UUID, request: Request) -> Response:
        """Return the lines a preview would change.

        Returns:
            One page.
        """
        return _page(Bound(request, open_db, settings, now), _items(run_id))

    @app.post("/api/v1/reclassify-runs/{run_id}:apply")
    def apply(
        run_id: UUID,
        body: ApplyBody,
        request: Request,
        if_match: Annotated[str | None, Header()] = None,
    ) -> Response:
        """Queue the accepted lines when the preview is still current.

        Returns:
            The job, or a refusal.
        """
        match = "" if if_match is None else if_match.strip().strip('"')
        bound = Bound(request, open_db, settings, now)
        return _run(bound, lambda db, actor: queue_apply(db, actor, run_id, body, match))

    @app.post("/api/v1/reclassify-runs/{run_id}:revert")
    def revert(run_id: UUID, request: Request) -> Response:
        """Restore lines that still match the applied preview.

        Returns:
            How many lines were restored.
        """
        bound = Bound(request, open_db, settings, now)
        return _run(bound, lambda db, actor: revert_run(db, actor, run_id))


def _list(
    db: DbSession,
    _actor: Actor,
    cursor: UUID | None,
    limit: int,
    _params: dict[str, str],
) -> Outcome:
    """List previews.

    Returns:
        The page.
    """
    return list_runs(db, cursor, limit)


def _items(run_id: UUID) -> Callable[[DbSession, Actor, UUID | None, int, dict[str, str]], Outcome]:
    """Bind a preview id to the item page.

    Returns:
        The reader.
    """

    def read(
        db: DbSession,
        _actor: Actor,
        cursor: UUID | None,
        limit: int,
        params: dict[str, str],
    ) -> Outcome:
        """Return one page of items.

        Returns:
            The page.
        """
        scope_only = params.get("scope_change") == "true"
        return read_items(db, run_id, cursor, limit, scope_only=scope_only)

    return read


def _page(
    bound: Bound,
    action: Callable[[DbSession, Actor, UUID | None, int, dict[str, str]], Outcome],
) -> Response:
    """Return one page.

    Returns:
        The page, or a problem response.
    """
    params = dict(parse_qsl(bound.request.url.query, keep_blank_values=True))
    parsed, error = parse_cursor(params.get("cursor"))
    if error is not None:
        return problem(422, "invalid_cursor", _TITLES["invalid_cursor"])
    signed = require_user(bound.request, bound.open_db, bound.settings, bound.now)
    if isinstance(signed, JSONResponse):
        return signed
    user_id = UUID(signed.id)
    actor = Actor(user_id, bound.now())
    with bound.open_db() as db:
        return _sent(db, action(db, actor, parsed, _limit(params), params))


def _run(bound: Bound, action: _Action) -> Response:
    """Run one preview change.

    Returns:
        The JSON result, or a problem response.
    """
    signed = require_user(bound.request, bound.open_db, bound.settings, bound.now)
    if isinstance(signed, JSONResponse):
        return signed
    user_id = UUID(signed.id)
    actor = Actor(user_id, bound.now())
    with bound.open_db() as db:
        return _sent(db, action(db, actor))


def _sent(db: DbSession, outcome: Outcome) -> Response:
    """Commit a success. A stale preview is kept. Any other refusal rolls back.

    Returns:
        The response.
    """
    if outcome.code == "preview_stale":
        if commit_db(db) is not None:
            return problem(409, "conflict", _TITLES["conflict"])
        return problem(409, "preview_stale", _TITLES["preview_stale"])
    if outcome.code is not None:
        db.rollback()
        title = _TITLES.get(outcome.code, "The request failed.")
        return problem(outcome.status, outcome.code, title)
    if commit_db(db) is not None:
        return problem(409, "conflict", _TITLES["conflict"])
    response = JSONResponse(outcome.body, status_code=outcome.status)
    match = outcome.body.get("result_hash")
    if isinstance(match, str):
        response.headers["etag"] = f'"{match}"'
    return finish(response)


def _limit(params: dict[str, str]) -> int:
    """Read a page size. A missing or odd value stays at fifty.

    Returns:
        The page size, from 1 to 200.
    """
    raw = params.get("limit", "50")
    if not raw.isdecimal():
        return 50
    return min(max(int(raw), 1), 200)
