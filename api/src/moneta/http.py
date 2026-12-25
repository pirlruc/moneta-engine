"""Shared request helpers for the household and taxonomy routes."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from fastapi import Request
from psycopg import Error as PgError
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession
from starlette.responses import JSONResponse

from moneta.auth.payloads import UserView
from moneta.auth.signed import signed_session
from moneta.errors import finish, problem
from moneta.settings import Settings
from moneta_contracts.labels import LocalizedLabel

Clock = Callable[[], datetime]
Opener = Callable[[], DbSession]


@dataclass(frozen=True)
class Bound:
    """The request and the database opener a route closes over."""

    request: Request
    open_db: Opener
    settings: Settings
    now: Clock


class _Keyed(Protocol):
    """A row that has an id for cursor paging."""

    id: UUID


@dataclass(frozen=True)
class Listing[RowT]:
    """How one list is read and shown. `page` is its declared shape, when it has one."""

    query: Callable[[DbSession, UUID | None, int], list[RowT]]
    view: Callable[[RowT], dict[str, object]]
    page: type[BaseModel] | None = None


def send(model: type[BaseModel], document: object, status: int = 200) -> JSONResponse:
    """Check a document against its declared shape, then send it.

    A document that does not fit raises, so the answer is a 500 and not an undeclared shape.

    Returns:
        The JSON response.
    """
    checked = model.model_validate(document)
    body = checked.model_dump(mode="json", by_alias=True, exclude_unset=True)
    return finish(JSONResponse(body, status_code=status))


def _answer(model: type[BaseModel] | None, document: object, status: int = 200) -> JSONResponse:
    """Send through the model, or as built for a route that declares none yet.

    Returns:
        The JSON response.
    """
    if model is None:
        return finish(JSONResponse(document, status_code=status))
    return send(model, document, status)


def require_user(
    request: Request,
    open_db: Opener,
    settings: Settings,
    now: Clock,
) -> UserView | JSONResponse:
    """Return the signed-in user, or the refusal already built.

    Returns:
        The user, or a problem response.
    """
    signed = signed_session(request, open_db, settings, now)
    if isinstance(signed, JSONResponse):
        return signed
    return signed[0]


def commit(db: DbSession) -> str | None:
    """Commit, mapping a constraint failure to a stable code.

    Returns:
        `allocation_sum_mismatch` or `conflict`, or None when the commit succeeded.
    """
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        return _constraint(exc)
    return None


def _constraint(exc: IntegrityError) -> str:
    """Name the allocation-sum trigger. Every other constraint is a conflict.

    Returns:
        The stable error code.
    """
    origin = exc.orig
    if isinstance(origin, PgError) and _primary(origin) == "allocation_sum_mismatch":
        return "allocation_sum_mismatch"
    return "conflict"


def _primary(origin: PgError) -> str | None:
    """Read the database message.

    Returns:
        The primary message, or None.
    """
    if origin.diag is None:
        return None
    return origin.diag.message_primary


def parse_cursor(raw: str | None) -> tuple[UUID | None, str | None]:
    """Parse a cursor. An empty cursor means the first page.

    Returns:
        The UUID and None, or None and `invalid_cursor`.
    """
    if not raw:
        return None, None
    try:
        return UUID(raw), None
    except ValueError:
        return None, "invalid_cursor"


def next_cursor(ids: list[UUID], limit: int) -> tuple[list[UUID], str | None]:
    """Keep one page and name the next cursor.

    Returns:
        The ids on this page and the cursor for the following page.
    """
    if len(ids) <= limit:
        return ids, None
    kept = ids[:limit]
    return kept, str(kept[-1])


def label_dump(label: LocalizedLabel) -> dict[str, object]:
    """Store a label with the pt-PT key the database expects.

    Returns:
        The JSON object written to the label column.
    """
    stored: dict[str, object] = {"pt-PT": label.pt_pt}
    if label.en is not None:
        stored["en"] = label.en
    return stored


def label_text(raw: dict[str, object]) -> dict[str, str]:
    """Copy the string entries of a stored label.

    Returns:
        The bilingual label.
    """
    found: dict[str, str] = {}
    for key, value in raw.items():
        if isinstance(value, str):
            found[key] = value
    return found


def labelled(row_id: UUID, code: str, label: dict[str, object], kind: str) -> dict[str, object]:
    """Copy the fields a scope and a category share.

    Returns:
        The common JSON fields.
    """
    body: dict[str, object] = {}
    body["id"] = str(row_id)
    body["code"] = code
    body["label"] = label_text(label)
    body["kind"] = kind
    return body


def missing() -> JSONResponse:
    """Return the shared not-found problem.

    Returns:
        A 404 problem response.
    """
    return problem("not_found")


def load_page[RowT: _Keyed](
    bound: Bound,
    cursor: str | None,
    limit: int,
    listing: Listing[RowT],
) -> JSONResponse:
    """Return one page after checking the session and the cursor.

    Returns:
        The page, or a problem response.
    """
    user = require_user(bound.request, bound.open_db, bound.settings, bound.now)
    if isinstance(user, JSONResponse):
        return user
    parsed, error = parse_cursor(cursor)
    if error is not None:
        return problem("invalid_cursor")
    bounded = min(max(limit, 1), 200)
    with bound.open_db() as db:
        rows = listing.query(db, parsed, bounded)
    ids, nxt = next_cursor([row.id for row in rows], bounded)
    body = {"items": [listing.view(row) for row in rows[: len(ids)]], "next_cursor": nxt}
    return _answer(listing.page, body)


def created[RowT](
    db: DbSession,
    row: RowT,
    view: Callable[[RowT], dict[str, object]],
    note: Callable[[], None] | None = None,
    model: type[BaseModel] | None = None,
) -> JSONResponse:
    """Insert a row and return it.

    Returns:
        The created JSON, or a conflict problem.
    """
    db.add(row)
    if note is not None:
        note()
    if commit(db) is not None:
        return problem("conflict")
    return _answer(model, view(row), status=201)


def saved[RowT](
    db: DbSession,
    row: RowT,
    view: Callable[[RowT], dict[str, object]],
    note: Callable[[], None] | None = None,
    model: type[BaseModel] | None = None,
) -> JSONResponse:
    """Commit an edited row and return it.

    Returns:
        The updated JSON, or a conflict problem.
    """
    if note is not None:
        note()
    if commit(db) is not None:
        return problem("conflict")
    return _answer(model, view(row))
