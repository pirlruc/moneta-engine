"""Scopes and the joint shares that belong to them."""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import FastAPI, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSession
from starlette.responses import JSONResponse, Response

from moneta.errors import problem
from moneta.http import (
    Bound,
    Clock,
    Listing,
    Opener,
    commit,
    created,
    label_dump,
    labelled,
    load_page,
    missing,
    require_user,
    send,
)
from moneta.models import Scope, ScopeShare
from moneta.schemas.scopes import ScopePage, ScopeView, SharesResult
from moneta.settings import Settings
from moneta_contracts.labels import LocalizedLabel
from moneta_contracts.taxonomy import ScopeDraft


class ScopePatch(BaseModel):
    """The label a scope edit may change."""

    model_config = ConfigDict(extra="forbid")

    label: LocalizedLabel | None = None


class ShareDraft(BaseModel):
    """One member's share of a joint scope on one date."""

    model_config = ConfigDict(extra="forbid")

    member_id: UUID
    share_bp: Annotated[int, Field(ge=0, le=10000)]
    valid_from: date


class SharesBody(BaseModel):
    """The shares that replace one date."""

    model_config = ConfigDict(extra="forbid")

    shares: list[ShareDraft]


def _view(row: Scope) -> dict[str, object]:
    """Copy the public fields of a scope.

    Returns:
        The scope JSON.
    """
    body = labelled(row.id, row.code, row.label, row.kind)
    body["member_id"] = None if row.member_id is None else str(row.member_id)
    return body


def _shares_match(parts: list[ShareDraft]) -> bool:
    """Return whether every share is on one date and the parts sum to 10000."""
    if not parts:
        return False
    day = parts[0].valid_from
    total = 0
    for part in parts:
        if part.valid_from != day:
            return False
        total += part.share_bp
    return total == 10000


def add_scope_routes(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the scope routes."""
    _add_scope_routes_0(app, settings, open_db, now)
    _add_scope_routes_1(app, settings, open_db, now)
    _add_scope_routes_2(app, settings, open_db, now)
    _add_scope_routes_3(app, settings, open_db, now)


def _scopes(db: DbSession, parsed: UUID | None, limit: int) -> list[Scope]:
    """Return one extra scope so the page can name its cursor.

    Returns:
        The scope rows.
    """
    stmt = select(Scope).order_by(Scope.id)
    if parsed is not None:
        stmt = stmt.where(Scope.id > parsed)
    return list(db.scalars(stmt.limit(limit + 1)))


def _add_scope_routes_0(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register one route."""

    @app.get("/api/v1/scopes", response_model=ScopePage)
    def list_scopes(request: Request, limit: int = 50, cursor: str | None = None) -> Response:
        """List scopes.

        Returns:
            One page of scopes, or a problem response.
        """
        return load_page(
            Bound(request, open_db, settings, now),
            cursor,
            limit,
            Listing(_scopes, _view, ScopePage),
        )


def _add_scope_routes_1(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register one route."""

    @app.post("/api/v1/scopes", status_code=201, response_model=ScopeView)
    def create_scope(body: ScopeDraft, request: Request) -> Response:
        """Add a scope.

        Returns:
            The new scope, or a problem response.
        """
        if isinstance(user := require_user(request, open_db, settings, now), JSONResponse):
            return user
        row = Scope(
            code=body.code,
            label=label_dump(body.label),
            kind=body.kind.value,
            member_id=body.member_id,
        )
        with open_db() as db:
            return created(db, row, _view, model=ScopeView)


def _add_scope_routes_2(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register one route."""

    @app.put("/api/v1/scopes/{scope_id}/shares", response_model=SharesResult)
    def replace_shares(scope_id: UUID, body: SharesBody, request: Request) -> Response:
        """Replace the shares of one scope for one date.

        Returns:
            The stored shares, or a problem response.
        """
        if isinstance(user := require_user(request, open_db, settings, now), JSONResponse):
            return user
        if not _shares_match(body.shares):
            return problem("share_sum")
        day = body.shares[0].valid_from
        with open_db() as db:
            scope = db.get(Scope, scope_id)
            if scope is None:
                return missing()
            db.execute(
                delete(ScopeShare).where(
                    ScopeShare.scope_id == scope_id,
                    ScopeShare.valid_from == day,
                )
            )
            for part in body.shares:
                db.add(
                    ScopeShare(
                        scope_id=scope_id,
                        member_id=part.member_id,
                        share_bp=part.share_bp,
                        valid_from=part.valid_from,
                    )
                )
            if commit(db) == "conflict":
                return problem("conflict")
        payload = {
            "shares": [
                {
                    "member_id": str(part.member_id),
                    "share_bp": part.share_bp,
                    "valid_from": part.valid_from.isoformat(),
                }
                for part in body.shares
            ]
        }
        return send(SharesResult, payload)


def _add_scope_routes_3(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register one route."""

    @app.patch("/api/v1/scopes/{scope_id}", response_model=ScopeView)
    def patch_scope(scope_id: UUID, body: ScopePatch, request: Request) -> Response:
        """Replace a scope label.

        Returns:
            The updated scope, or a problem response.
        """
        if isinstance(user := require_user(request, open_db, settings, now), JSONResponse):
            return user
        with open_db() as db:
            row = db.get(Scope, scope_id)
            if row is None:
                return missing()
            if body.label is not None:
                row.label = label_dump(body.label)
            if commit(db) == "conflict":
                return problem("conflict")
            return send(ScopeView, _view(row))
