"""Registered lines. Confirm remains the only way to register an imported line."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, Query, Request
from sqlalchemy.orm import Session as DbSession
from starlette.responses import JSONResponse, Response

from moneta.errors import finish, problem
from moneta.http import Clock, Opener, commit, parse_cursor, require_user
from moneta.ledger.bodies import AllocationReplace, BulkUpdate, LinkBody, ManualEntry, NoteEdit
from moneta.ledger.edit import bulk_update, edit_notes, replace_allocations
from moneta.ledger.entry import add_link, manual_entry, remove_link
from moneta.ledger.outcome import Outcome
from moneta.ledger.query import TxnDates, TxnFlags, TxnIds, TxnQuery, TxnText, list_txns
from moneta.ledger.view import detail, item_view
from moneta.settings import Settings

_Action = Callable[[DbSession, UUID], Outcome]

_TITLES = {
    "not_found": "Not found.",
    "conflict": "That value is already in use.",
    "allocation_sum_mismatch": "The parts do not add up to the line.",
    "sign": "A part has the wrong sign.",
    "empty": "A line needs a part.",
    "scope_required": "The account needs a default scope.",
    "cash_account_required": "A cash account is required.",
    "invalid_body": "The body is invalid.",
    "invalid_cursor": "The cursor is invalid.",
    "attestation_mismatch": "The scope summary does not match.",
}


def _dates(
    start: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
    amount_min: int | None = None,
    amount_max: int | None = None,
) -> TxnDates:
    """Read the date and amount filters.

    Returns:
        The date query.
    """
    return TxnDates(start, to, amount_min, amount_max)


def _words(
    kind: str | None = None,
    merchant_key: str | None = None,
    q: str | None = None,
    confirmed_by: UUID | None = None,
) -> TxnText:
    """Read the text filters.

    Returns:
        The text query.
    """
    return TxnText(kind, merchant_key, q, confirmed_by)


def _ids(
    account_ids: Annotated[list[UUID] | None, Query()] = None,
    scope_ids: Annotated[list[UUID] | None, Query()] = None,
    category_ids: Annotated[list[UUID] | None, Query()] = None,
    subcategory_ids: Annotated[list[UUID] | None, Query()] = None,
    tag_ids: Annotated[list[UUID] | None, Query()] = None,
) -> TxnIds:
    """Read the identifier filters.

    Returns:
        The id query.
    """
    return TxnIds(
        tuple(account_ids or ()),
        tuple(scope_ids or ()),
        tuple(category_ids or ()),
        tuple(subcategory_ids or ()),
        tuple(tag_ids or ()),
    )


@dataclass(frozen=True)
class _Page:
    """The page and the text filters of a ledger list."""

    dates: TxnDates
    words: TxnText
    cursor: UUID | None
    error: str | None
    limit: int


def _page(
    dates: Annotated[TxnDates, Depends(_dates)],
    words: Annotated[TxnText, Depends(_words)],
    cursor: str | None = None,
    limit: int = 50,
) -> _Page:
    """Read the page filters.

    Returns:
        The page query.
    """
    parsed, error = parse_cursor(cursor)
    return _Page(dates, words, parsed, error, limit)


def _flags(
    source: str | None = None,
    has_split: bool | None = None,
    linked: bool | None = None,
) -> TxnFlags:
    """Read the part and link flags.

    Returns:
        The flag query.
    """
    return TxnFlags(source, has_split, linked)


def add_transaction_routes(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the ledger routes."""
    _add_read(app, settings, open_db, now)
    _add_edit(app, settings, open_db, now)
    _add_links(app, settings, open_db, now)


def _add_read(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the list and the detail."""

    @app.get("/api/v1/transactions")
    def list_transactions(
        request: Request,
        page: Annotated[_Page, Depends(_page)],
        ids: Annotated[TxnIds, Depends(_ids)],
        flags: Annotated[TxnFlags, Depends(_flags)],
    ) -> Response:
        """List registered lines.

        Returns:
            One page, or a problem response.
        """
        refused = _signed(request, settings, open_db, now)
        if refused is not None:
            return refused
        if page.error is not None:
            return problem(422, page.error, _TITLES[page.error])
        chosen = TxnQuery(page.dates, page.words, ids, flags)
        bounded = min(max(page.limit, 1), 200)
        with open_db() as db:
            rows, nxt = list_txns(db, chosen, page.cursor, bounded)
        body = {"items": [item_view(row) for row in rows], "next_cursor": nxt}
        return finish(JSONResponse(body))

    @app.get("/api/v1/transactions/{txn_id}")
    def read_transaction(txn_id: UUID, request: Request) -> Response:
        """Read one registered line.

        Returns:
            The line, or a problem response.
        """
        refused = _signed(request, settings, open_db, now)
        if refused is not None:
            return refused
        document = _load(open_db, txn_id)
        if document is None:
            return problem(404, "not_found", _TITLES["not_found"])
        return finish(JSONResponse(document))


def _add_edit(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the note, allocation, bulk, and manual routes."""

    def run(request: Request, action: _Action) -> Response:
        """Commit one edit.

        Returns:
            The response.
        """
        return _act(request, settings, open_db, now, action)

    @app.patch("/api/v1/transactions/{txn_id}")
    def patch_notes(txn_id: UUID, body: NoteEdit, request: Request) -> Response:
        """Replace the note. Source fields stay as confirmed.

        Returns:
            The line, or a problem response.
        """
        return run(request, lambda db, user: edit_notes(db, txn_id, body.notes, user, now()))

    @app.put("/api/v1/transactions/{txn_id}/allocations")
    def put_allocations(txn_id: UUID, body: AllocationReplace, request: Request) -> Response:
        """Replace the parts. Their sum must equal the line.

        Returns:
            The line, or a problem response.
        """
        return run(request, lambda db, user: replace_allocations(db, txn_id, body, user, now()))

    @app.post("/api/v1/transactions:bulk-update")
    def post_bulk(body: BulkUpdate, request: Request) -> Response:
        """Set labels on every part of each selected line.

        Returns:
            The count, or a problem response.
        """
        return run(request, lambda db, user: bulk_update(db, body, user, now()))

    @app.post("/api/v1/transactions", status_code=201)
    def post_manual(body: ManualEntry, request: Request) -> Response:
        """Register a cash line. The form is the confirmation.

        Returns:
            The line, or a problem response.
        """
        return run(request, lambda db, user: manual_entry(db, body, user, now()))


def _add_links(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the link routes."""

    def run(request: Request, action: _Action) -> Response:
        """Commit one link change.

        Returns:
            The response.
        """
        return _act(request, settings, open_db, now, action)

    @app.post("/api/v1/transactions/{txn_id}/links", status_code=201)
    def post_link(txn_id: UUID, body: LinkBody, request: Request) -> Response:
        """Link this line to another registered line.

        Returns:
            The link, or a problem response.
        """
        return run(request, lambda db, user: add_link(db, txn_id, body, user, now()))

    @app.delete("/api/v1/transactions/{txn_id}/links/{link_id}", status_code=204)
    def delete_link(txn_id: UUID, link_id: UUID, request: Request) -> Response:
        """Remove a link that touches this line.

        Returns:
            An empty success, or a problem response.
        """
        return run(request, lambda db, user: remove_link(db, txn_id, link_id, user, now()))


def _signed(
    request: Request,
    settings: Settings,
    open_db: Opener,
    now: Clock,
) -> JSONResponse | None:
    """Return the refusal when the caller is not signed in.

    Returns:
        A problem response, or None.
    """
    user = require_user(request, open_db, settings, now)
    if isinstance(user, JSONResponse):
        return user
    return None


def _load(open_db: Opener, txn_id: UUID) -> dict[str, object] | None:
    """Read one line.

    Returns:
        The document, or None.
    """
    with open_db() as db:
        return detail(db, txn_id)


def _act(
    request: Request,
    settings: Settings,
    open_db: Opener,
    now: Clock,
    action: _Action,
) -> Response:
    """Run one mutation and commit it when it succeeded.

    Returns:
        The JSON result, or a problem response.
    """
    user = require_user(request, open_db, settings, now)
    if isinstance(user, JSONResponse):
        return user
    with open_db() as db:
        outcome = action(db, UUID(user.id))
        if outcome.code is not None:
            db.rollback()
            return _problem(outcome)
        refused = commit(db)
    return _saved(outcome, refused)


def _problem(outcome: Outcome) -> JSONResponse:
    """Build a problem response.

    Returns:
        The problem response.
    """
    code = outcome.code or "invalid_body"
    return problem(outcome.status, code, _TITLES.get(code, "The request was refused."))


def _saved(outcome: Outcome, refused: str | None) -> Response:
    """Return the committed document, or the constraint failure.

    Returns:
        The response.
    """
    if refused == "allocation_sum_mismatch":
        return problem(422, refused, _TITLES[refused])
    if refused is not None:
        return problem(409, "conflict", _TITLES["conflict"])
    if outcome.status == 204:
        return finish(Response(status_code=204))
    return finish(JSONResponse(outcome.body, status_code=outcome.status))
