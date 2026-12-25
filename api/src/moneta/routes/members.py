"""Household members."""

from uuid import UUID

from fastapi import FastAPI, Request
from pydantic import BaseModel, ConfigDict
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
from moneta.models import HouseholdMember
from moneta.schemas.members import MemberPage, MemberView
from moneta.settings import Settings
from moneta_contracts.enums import MemberKind
from moneta_contracts.taxonomy import MemberDraft


class MemberPatch(BaseModel):
    """Fields a member edit may change."""

    model_config = ConfigDict(extra="forbid")

    display_name: str | None = None
    kind: MemberKind | None = None
    is_settlement_party: bool | None = None
    active: bool | None = None


def _view(row: HouseholdMember) -> dict[str, object]:
    """Copy the public fields of a member.

    Returns:
        The member JSON.
    """
    return {
        "id": str(row.id),
        "display_name": row.display_name,
        "kind": row.kind,
        "is_settlement_party": row.is_settlement_party,
        "active": row.active,
    }


def add_member_routes(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the member routes."""
    _add_list(app, settings, open_db, now)
    _add_create(app, settings, open_db, now)
    _add_patch(app, settings, open_db, now)


def _members(db: DbSession, parsed: UUID | None, limit: int) -> list[HouseholdMember]:
    """Return one extra member so the page can name its cursor.

    Returns:
        The member rows.
    """
    stmt = select(HouseholdMember).order_by(HouseholdMember.id)
    if parsed is not None:
        stmt = stmt.where(HouseholdMember.id > parsed)
    return list(db.scalars(stmt.limit(limit + 1)))


def _add_list(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the member list."""

    @app.get("/api/v1/members", response_model=MemberPage)
    def list_members(request: Request, limit: int = 50, cursor: str | None = None) -> Response:
        """List household members.

        Returns:
            One page of members, or a problem response.
        """
        return load_page(
            Bound(request, open_db, settings, now),
            cursor,
            limit,
            Listing(_members, _view, MemberPage),
        )


def _add_create(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register member creation."""

    @app.post("/api/v1/members", status_code=201, response_model=MemberView)
    def create_member(body: MemberDraft, request: Request) -> Response:
        """Add a household member.

        Returns:
            The new member, or a problem response.
        """
        if isinstance(user := require_user(request, open_db, settings, now), JSONResponse):
            return user
        row = HouseholdMember(
            display_name=body.display_name,
            kind=body.kind.value,
            is_settlement_party=body.is_settlement_party,
        )
        with open_db() as db:
            return created(db, row, _view, model=MemberView)


def _add_patch(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register member edits."""

    @app.patch("/api/v1/members/{member_id}", response_model=MemberView)
    def patch_member(member_id: UUID, body: MemberPatch, request: Request) -> Response:
        """Edit a household member.

        Returns:
            The updated member, or a problem response.
        """
        if isinstance(user := require_user(request, open_db, settings, now), JSONResponse):
            return user
        with open_db() as db:
            row = db.get(HouseholdMember, member_id)
            if row is None:
                return missing()
            _apply_member(row, body)
            return saved(db, row, _view, model=MemberView)


def _apply_member(row: HouseholdMember, body: MemberPatch) -> None:
    """Copy the fields the patch actually sent."""
    if body.display_name is not None:
        row.display_name = body.display_name
    if body.kind is not None:
        row.kind = body.kind.value
    if body.is_settlement_party is not None:
        row.is_settlement_party = body.is_settlement_party
    if body.active is not None:
        row.active = body.active
