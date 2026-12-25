"""Accounts. The raw identifier is never accepted or returned."""

from uuid import UUID

from fastapi import FastAPI, Request
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from starlette.responses import JSONResponse, Response

from moneta.http import (
    Bound,
    Clock,
    Listing,
    Opener,
    created,
    load_page,
    missing,
    require_user,
    saved,
)
from moneta.models import Account, Scope
from moneta.schemas.accounts import AccountPage, AccountView
from moneta.settings import Settings
from moneta_contracts.taxonomy import AccountDraft


def _view(row: Account) -> dict[str, object]:
    """Copy the public fields of an account.

    Returns:
        The account JSON. The identifier HMAC stays in the database.
    """
    scope = None if row.default_scope_id is None else str(row.default_scope_id)
    return {
        "id": str(row.id),
        "name": row.name,
        "kind": row.kind,
        "institution": row.institution,
        "currency": row.currency,
        "default_scope_id": scope,
    }


def add_account_routes(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the account routes."""
    _add_account_routes_0(app, settings, open_db, now)
    _add_account_routes_1(app, settings, open_db, now)
    _add_account_routes_2(app, settings, open_db, now)


def _accounts(db: DbSession, parsed: UUID | None, limit: int) -> list[Account]:
    """Return one extra account so the page can name its cursor.

    Returns:
        The account rows.
    """
    stmt = select(Account).order_by(Account.id)
    if parsed is not None:
        stmt = stmt.where(Account.id > parsed)
    return list(db.scalars(stmt.limit(limit + 1)))


def _add_account_routes_0(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register one route."""

    @app.get("/api/v1/accounts", response_model=AccountPage)
    def list_accounts(request: Request, limit: int = 50, cursor: str | None = None) -> Response:
        """List accounts.

        Returns:
            One page of accounts, or a problem response.
        """
        return load_page(
            Bound(request, open_db, settings, now),
            cursor,
            limit,
            Listing(_accounts, _view, AccountPage),
        )


def _add_account_routes_1(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register one route."""

    @app.post("/api/v1/accounts", status_code=201, response_model=AccountView)
    def create_account(body: AccountDraft, request: Request) -> Response:
        """Add an account.

        Returns:
            The new account, or a problem response.
        """
        if isinstance(user := require_user(request, open_db, settings, now), JSONResponse):
            return user
        with open_db() as db:
            scope_id = _scope_id(db, body.default_scope_code)
            if body.default_scope_code is not None and scope_id is None:
                return missing()
            row = Account(
                name=body.name,
                kind=body.kind.value,
                institution=body.institution,
                currency=body.currency,
                default_scope_id=scope_id,
            )
            return created(db, row, _view, model=AccountView)


def _add_account_routes_2(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register one route."""

    @app.patch("/api/v1/accounts/{account_id}", response_model=AccountView)
    def patch_account(account_id: UUID, body: AccountDraft, request: Request) -> Response:
        """Replace the public fields of an account.

        Returns:
            The updated account, or a problem response.
        """
        if isinstance(user := require_user(request, open_db, settings, now), JSONResponse):
            return user
        with open_db() as db:
            row = db.get(Account, account_id)
            if row is None:
                return missing()
            scope_id = _scope_id(db, body.default_scope_code)
            if body.default_scope_code is not None and scope_id is None:
                return missing()
            row.name = body.name
            row.kind = body.kind.value
            row.institution = body.institution
            row.currency = body.currency
            row.default_scope_id = scope_id
            return saved(db, row, _view, model=AccountView)


def _scope_id(db: DbSession, code: str | None) -> UUID | None:
    """Look up a scope by code.

    Returns:
        The scope id, or None when the code is absent or unknown.
    """
    if code is None:
        return None
    row = db.scalars(select(Scope).where(Scope.code == code)).first()
    return None if row is None else row.id
