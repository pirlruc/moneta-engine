"""Joint and member reports. Pending rows are counted and not added."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session as DbSession
from starlette.responses import JSONResponse, Response

from moneta.errors import finish, problem
from moneta.http import Clock, Opener, missing, require_user
from moneta.reports.ledger import (
    category_labels,
    pending_between,
    personal_code,
    share_bp,
    slices_between,
)
from moneta.reports.present import JointView, MemberView, joint_document, member_document
from moneta.settings import Settings

Mode = Literal["corrected", "legacy"]
Group = Literal["month", "semester", "year"]


class _Span(BaseModel):
    """A date window."""

    model_config = ConfigDict(populate_by_name=True)

    start: Annotated[date, Field(alias="from")]
    end: Annotated[date, Field(alias="to")]


class _Window(_Span):
    """The period and the grouping a report reads."""

    mode: Mode = "corrected"
    group: Group = "month"


def add_report_routes(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the joint and member report routes."""
    _add_joint(app, settings, open_db, now)
    _add_member(app, settings, open_db, now)


def _add_joint(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the joint report."""

    @app.get("/api/v1/reports/joint")
    def joint_report(request: Request, window: Annotated[_Window, Query()]) -> Response:
        """Return joint totals for a period. Pending rows stay out of the totals.

        Returns:
            The report, or a problem response.
        """
        signed = require_user(request, open_db, settings, now)
        if isinstance(signed, JSONResponse):
            return signed
        refused = _range(window)
        if refused is not None:
            return refused
        with open_db() as db:
            body = _joint(db, window)
        return finish(JSONResponse(body))


def _add_member(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register one member report."""

    @app.get("/api/v1/reports/members/{member_id}")
    def member_report(
        member_id: UUID,
        request: Request,
        window: Annotated[_Window, Query()],
    ) -> Response:
        """Return one adult's totals. Pending rows stay out of the totals.

        Returns:
            The report, or a problem response.
        """
        signed = require_user(request, open_db, settings, now)
        if isinstance(signed, JSONResponse):
            return signed
        refused = _range(window)
        if refused is not None:
            return refused
        with open_db() as db:
            body = _member(db, member_id, window)
        if body is None:
            return missing()
        return finish(JSONResponse(body))


def _joint(db: DbSession, window: _Window) -> dict[str, object]:
    """Build the joint document.

    Returns:
        The document.
    """
    view = JointView(
        legacy=window.mode == "legacy",
        group=window.group,
        pending=pending_between(db, window.start, window.end),
        labels=category_labels(db),
    )
    return joint_document(slices_between(db, window.start, window.end), view)


def _member(db: DbSession, member_id: UUID, window: _Window) -> dict[str, object] | None:
    """Build one member document when the member has a personal scope.

    Returns:
        The document, or None when the scope is missing.
    """
    scope = personal_code(db, member_id)
    if scope is None:
        return None
    view = MemberView(
        scope=scope,
        legacy=window.mode == "legacy",
        group=window.group,
        share=share_bp(db, member_id, window.end),
        pending=pending_between(db, window.start, window.end),
    )
    return member_document(slices_between(db, window.start, window.end), view)


def _range(window: _Window) -> JSONResponse | None:
    """Refuse a period that ends before it starts.

    Returns:
        A problem response, or None when the period is usable.
    """
    if window.start > window.end:
        return problem(422, "invalid_body", "The body is invalid.")
    return None
