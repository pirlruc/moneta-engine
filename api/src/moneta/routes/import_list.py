"""List uploads and read one batch. Neither route registers a line."""

from uuid import UUID

from fastapi import FastAPI, Request
from starlette.responses import JSONResponse, Response

from moneta.errors import finish, problem
from moneta.http import Clock, Opener, parse_cursor, require_user
from moneta.settings import Settings
from moneta.staging.history import batch_detail, list_batches


def add_import_list_routes(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the import history routes."""

    @app.get("/api/v1/imports")
    def list_imports(
        request: Request,
        limit: int = 50,
        cursor: str | None = None,
        account_id: UUID | None = None,
    ) -> Response:
        """List uploads, newest first.

        Returns:
            One page, or a problem response.
        """
        refused = _signed(request, settings, open_db, now)
        if refused is not None:
            return refused
        parsed, error = parse_cursor(cursor)
        if error is not None:
            return problem(422, error, "The cursor is invalid.")
        with open_db() as db:
            items, nxt = list_batches(db, account_id, parsed, _bounded(limit))
        return finish(JSONResponse({"items": items, "next_cursor": nxt}))

    @app.get("/api/v1/imports/{batch_id}")
    def read_import(batch_id: UUID, request: Request) -> Response:
        """Read one upload.

        Returns:
            The batch, or a missing response.
        """
        refused = _signed(request, settings, open_db, now)
        if refused is not None:
            return refused
        with open_db() as db:
            body = batch_detail(db, batch_id)
        if body is None:
            return problem(404, "not_found", "Not found.")
        return finish(JSONResponse(body))


def _signed(
    request: Request,
    settings: Settings,
    open_db: Opener,
    now: Clock,
) -> JSONResponse | None:
    """Require a session.

    Returns:
        A problem response, or None when the caller is signed in.
    """
    signed = require_user(request, open_db, settings, now)
    if isinstance(signed, JSONResponse):
        return signed
    return None


def _bounded(limit: int) -> int:
    """Clamp a page size to the list cap.

    Returns:
        A limit from 1 to 200.
    """
    return min(max(limit, 1), 200)
