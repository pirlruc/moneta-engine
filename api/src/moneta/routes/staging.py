"""The review inbox. A line is registered only by confirm."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, Query, Request
from sqlalchemy.orm import Session as DbSession
from starlette.responses import JSONResponse, Response

from moneta.errors import finish, problem
from moneta.http import Clock, Opener, commit, parse_cursor, require_user
from moneta.settings import Settings
from moneta.staging.bodies import BulkConfirm, ConfirmBody, ProposalEdit, SkipBody
from moneta.staging.confirm import confirm_many, confirm_one
from moneta.staging.inbox import edit_row, reopen_row, skip_rows
from moneta.staging.ledger import Verdict
from moneta.staging.review import RowFilter, RowFlags, RowQuery, list_rows, row_view, summary
from moneta_contracts.api import Problem
from moneta_contracts.errors import FieldError

_Action = Callable[[DbSession, UUID], Verdict]


@dataclass(frozen=True)
class _Page:
    """The page and identity filters of an inbox list."""

    limit: int
    cursor: str | None
    batch_id: UUID | None
    status: str | None
    band: str | None


@dataclass(frozen=True)
class _Flags:
    """The proposal filters of an inbox list."""

    account_ids: tuple[UUID, ...]
    scope_ids: tuple[UUID, ...]
    default_scope: bool | None
    possible: bool | None
    text: str | None


def _page(
    limit: int = 50,
    cursor: str | None = None,
    batch_id: UUID | None = None,
    status: str | None = None,
    confidence_band: str | None = None,
) -> _Page:
    """Read the page filters.

    Returns:
        The page query.
    """
    return _Page(limit, cursor, batch_id, status, confidence_band)


def _flags(
    account_ids: Annotated[list[UUID] | None, Query()] = None,
    scope_ids: Annotated[list[UUID] | None, Query()] = None,
    is_default_scope: bool | None = None,
    possible_duplicate: bool | None = None,
    q: str | None = None,
) -> _Flags:
    """Read the proposal filters.

    Returns:
        The flag query.
    """
    return _Flags(
        tuple(account_ids or ()),
        tuple(scope_ids or ()),
        is_default_scope,
        possible_duplicate,
        q,
    )


def add_staging_routes(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the inbox routes."""
    _add_read(app, settings, open_db, now)
    _add_write(app, settings, open_db, now)


def _add_read(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the list and the summary."""

    @app.get("/api/v1/staging/rows")
    def list_inbox(
        request: Request,
        page: Annotated[_Page, Depends(_page)],
        flags: Annotated[_Flags, Depends(_flags)],
    ) -> Response:
        """List inbox rows. A confirmation group is returned together.

        Returns:
            One page, or a problem response.
        """
        user = require_user(request, open_db, settings, now)
        if isinstance(user, JSONResponse):
            return user
        parsed, error = parse_cursor(page.cursor)
        if error is not None:
            return problem(422, error, "The cursor is invalid.")
        chosen = RowFilter(
            RowQuery(page.batch_id, flags.account_ids, page.status),
            RowFlags(page.band, flags.scope_ids, flags.default_scope, flags.possible, flags.text),
        )
        bounded = min(max(page.limit, 1), 200)
        with open_db() as db:
            rows, nxt = list_rows(db, chosen, parsed, bounded)
        body = {"items": [row_view(row) for row in rows], "next_cursor": nxt}
        return finish(JSONResponse(body))

    @app.get("/api/v1/staging/summary")
    def inbox_summary(request: Request) -> Response:
        """Count pending rows by batch, scope, and month.

        Returns:
            The summary, or a problem response.
        """
        user = require_user(request, open_db, settings, now)
        if isinstance(user, JSONResponse):
            return user
        with open_db() as db:
            return finish(JSONResponse(summary(db)))


def _add_write(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the mutations. Confirm is the only one that writes the ledger."""

    @app.patch("/api/v1/staging/rows/{row_id}")
    def patch_row(row_id: UUID, body: ProposalEdit, request: Request) -> Response:
        """Replace a proposal before it is confirmed.

        Returns:
            The row, or a problem response.
        """
        return _act(request, settings, open_db, now, lambda db, user: edit_row(db, row_id, body))

    @app.post("/api/v1/staging/rows/{row_id}:confirm")
    def confirm_row(row_id: UUID, body: ConfirmBody, request: Request) -> Response:
        """Register one row, or its confirmation group, in the ledger.

        Returns:
            The transaction ids, or a refusal.
        """
        return _act(
            request,
            settings,
            open_db,
            now,
            lambda db, user: confirm_one(db, row_id, body, user, now()),
        )

    @app.post("/api/v1/staging:confirm")
    def confirm_page(body: BulkConfirm, request: Request) -> Response:
        """Register a page of rows when the attestation matches.

        Returns:
            The transaction ids, or a refusal.
        """
        return _act(
            request,
            settings,
            open_db,
            now,
            lambda db, user: confirm_many(db, body, user, now()),
        )

    @app.post("/api/v1/staging/rows:skip")
    def skip(body: SkipBody, request: Request) -> Response:
        """Set rows aside without registering them.

        Returns:
            The count, or a problem response.
        """
        return _act(
            request,
            settings,
            open_db,
            now,
            lambda db, user: skip_rows(db, body, user, now()),
        )

    @app.post("/api/v1/staging/rows/{row_id}:reopen")
    def reopen(row_id: UUID, request: Request) -> Response:
        """Return a skipped row to pending.

        Returns:
            The row, or a problem response.
        """
        return _act(
            request,
            settings,
            open_db,
            now,
            lambda db, user: reopen_row(db, row_id, user, now()),
        )


def _act(
    request: Request,
    settings: Settings,
    open_db: Opener,
    now: Clock,
    action: _Action,
) -> Response:
    """Run one inbox mutation and commit it when it succeeded.

    Returns:
        The JSON result, or a problem response.
    """
    user = require_user(request, open_db, settings, now)
    if isinstance(user, JSONResponse):
        return user
    with open_db() as db:
        verdict = _call(action, db, UUID(user.id))
        if verdict.code is not None:
            db.rollback()
            return _problem(verdict)
        refused = commit(db)
    if refused is not None:
        return problem(409, "conflict", "That value is already in use.")
    return finish(JSONResponse(verdict.body, status_code=verdict.status))


def _call(action: _Action, db: DbSession, user_id: UUID) -> Verdict:
    """Call the action.

    Returns:
        The verdict.
    """
    return action(db, user_id)


def _problem(verdict: Verdict) -> JSONResponse:
    """Build a problem response, attaching a proposal when the hash moved.

    Returns:
        The problem response.
    """
    title = _TITLES.get(verdict.code or "", "The request was refused.")
    body = Problem(title=title, status=verdict.status, code=verdict.code or "invalid_body")
    dumped = body.model_dump()
    proposal = verdict.body.get("proposal")
    if proposal is not None:
        dumped["errors"] = [
            FieldError(
                pointer="/proposal_hash",
                code="proposal_changed",
                message="The proposal changed.",
            ).model_dump()
        ]
        dumped["proposal"] = proposal
        dumped["row_id"] = verdict.body.get("row_id")
    response = JSONResponse(
        dumped,
        status_code=verdict.status,
        media_type="application/problem+json",
    )
    return finish(response)


_TITLES = {
    "not_found": "Not found.",
    "conflict": "That row is not awaiting confirmation.",
    "proposal_changed": "The proposal changed.",
    "attestation_mismatch": "The attestation does not match the selected rows.",
    "scope_required": "The account needs a default scope.",
    "group_incomplete": "A confirmation group is decided together.",
    "cash_account_required": "A cash account is required.",
    "invalid_body": "The body is invalid.",
    "invalid_cursor": "The cursor is invalid.",
}
