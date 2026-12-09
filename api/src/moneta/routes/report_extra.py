"""Dashboard, annual, trend, tag, cash, cashback, card, and CSV reports."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session as DbSession
from starlette.responses import JSONResponse, Response, StreamingResponse

from moneta.errors import finish, problem
from moneta.http import Clock, Opener, missing, require_user
from moneta.reports.cashread import (
    card_document,
    cash_document,
    cashback_document,
    dashboard_unexplained,
    find_program,
)
from moneta.reports.export_csv import export_csv
from moneta.reports.figures import Aside, Dash, annual_document, dashboard_document, trend_document
from moneta.reports.ledger import category_labels, pending_between
from moneta.reports.months import month_end, parse_month, shift_month, span_ok, year_ok
from moneta.reports.readout import (
    cetelem_cashback,
    merchants_in,
    recent_imports,
    spend_all,
    spend_between,
    tag_totals,
    trend_amounts,
)
from moneta.reports.settle import joint_transfer
from moneta.settings import Settings

_LEDGER_END = date(2100, 12, 31)
_LEDGER_START = date(2000, 1, 1)
_WINDOW = 12
Dimension = Literal["category", "subcategory", "tag", "beneficiary", "merchant"]
Lang = Literal["pt-PT", "en"]
Dialect = Literal["rfc4180", "excel-pt"]


class _Span(BaseModel):
    """A date window."""

    model_config = ConfigDict(populate_by_name=True)

    start: date = Field(alias="from")
    end: date = Field(alias="to")


class _Trend(_Span):
    """A series request."""

    dimension: Dimension
    key: str


class _Cashback(BaseModel):
    """A cashback year."""

    program: str = "cetelem"
    year: int
    include_inactive: bool = False


class _Export(_Span):
    """A CSV request."""

    lang: Lang = "pt-PT"
    dialect: Dialect = "rfc4180"


def add_extra_report_routes(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the remaining report routes. None of them registers a line."""
    _add_dashboard(app, settings, open_db, now)
    _add_annual(app, settings, open_db, now)
    _add_trends(app, settings, open_db, now)
    _add_tags(app, settings, open_db, now)
    _add_cashback(app, settings, open_db, now)
    _add_cash(app, settings, open_db, now)
    _add_cards(app, settings, open_db, now)
    _add_export(app, settings, open_db, now)


def _add_dashboard(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the dashboard."""

    @app.get("/api/v1/reports/dashboard")
    def dashboard_report(request: Request, month: str) -> Response:
        """Return one month. Pending rows stay out of the totals.

        Returns:
            The report, or a problem response.
        """
        refused = _signed(request, settings, open_db, now)
        if refused is not None:
            return refused
        parsed = parse_month(month)
        if parsed is None:
            return problem(422, "invalid_body", "The body is invalid.")
        with open_db() as db:
            body = _dashboard(db, parsed)
        return finish(JSONResponse(body))


def _add_annual(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the annual history."""

    @app.get("/api/v1/reports/annual")
    def annual_report(request: Request) -> Response:
        """Return expense totals for every year.

        Returns:
            The report, or a problem response.
        """
        refused = _signed(request, settings, open_db, now)
        if refused is not None:
            return refused
        with open_db() as db:
            body = annual_document(
                spend_all(db),
                category_labels(db),
                pending_between(db, _LEDGER_START, _LEDGER_END),
            )
        return finish(JSONResponse(body))


def _add_trends(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the trend series."""

    @app.get("/api/v1/reports/trends")
    def trend_report(request: Request, query: Annotated[_Trend, Query()]) -> Response:
        """Return a monthly series.

        Returns:
            The report, or a problem response.
        """
        refused = _signed(request, settings, open_db, now) or _span(query.start, query.end)
        if refused is not None:
            return refused
        if not _key_ok(query.dimension, query.key):
            return problem(422, "invalid_body", "The body is invalid.")
        with open_db() as db:
            amounts = trend_amounts(db, query.dimension, query.key, query.start, query.end)
            body = trend_document(
                amounts,
                query.start,
                query.end,
                pending_between(db, query.start, query.end),
            )
        return finish(JSONResponse(body))


def _add_tags(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the tag totals."""

    @app.get("/api/v1/reports/tags")
    def tag_report(request: Request, query: Annotated[_Span, Query()]) -> Response:
        """Return each tag's total and date span.

        Returns:
            The report, or a problem response.
        """
        refused = _signed(request, settings, open_db, now) or _span(query.start, query.end)
        if refused is not None:
            return refused
        with open_db() as db:
            body = {
                "pending": _figure(pending_between(db, query.start, query.end)),
                "tags": list(tag_totals(db, query.start, query.end)),
            }
        return finish(JSONResponse(body))


def _add_cashback(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the cashback report."""

    @app.get("/api/v1/reports/cashback")
    def cashback_report(request: Request, query: Annotated[_Cashback, Query()]) -> Response:
        """Return one programme for one year.

        Returns:
            The report, or a problem response.
        """
        refused = _signed(request, settings, open_db, now)
        if refused is not None:
            return refused
        if not year_ok(query.year):
            return problem(422, "invalid_body", "The body is invalid.")
        with open_db() as db:
            program = find_program(db, query.program, query.include_inactive)
            if program is None:
                return missing()
            opening = date(query.year, 1, 1)
            closing = date(query.year, 12, 31)
            body = cashback_document(
                db,
                program,
                query.year,
                pending_between(db, opening, closing),
            )
        return finish(JSONResponse(body))


def _add_cash(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the cash report."""

    @app.get("/api/v1/reports/cash")
    def cash_report(request: Request, query: Annotated[_Span, Query()]) -> Response:
        """Return withdrawals and itemized cash.

        Returns:
            The report, or a problem response.
        """
        refused = _signed(request, settings, open_db, now) or _span(query.start, query.end)
        if refused is not None:
            return refused
        with open_db() as db:
            body = cash_document(
                db,
                query.start,
                query.end,
                pending_between(db, query.start, query.end),
            )
        return finish(JSONResponse(body))


def _add_cards(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register card reconciliation."""

    @app.get("/api/v1/reports/card-reconciliation")
    def card_report(request: Request) -> Response:
        """Return each statement's status and difference.

        Returns:
            The report, or a problem response.
        """
        refused = _signed(request, settings, open_db, now)
        if refused is not None:
            return refused
        with open_db() as db:
            body = card_document(db, pending_between(db, _LEDGER_START, _LEDGER_END))
        return finish(JSONResponse(body))


def _add_export(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the CSV export."""

    @app.get("/api/v1/exports/transactions.csv")
    def export_report(request: Request, query: Annotated[_Export, Query()]) -> Response:
        """Stream confirmed allocations. Pending rows are left out.

        Returns:
            The file, or a problem response.
        """
        refused = _signed(request, settings, open_db, now) or _span(query.start, query.end)
        if refused is not None:
            return refused
        with open_db() as db:
            text = export_csv(db, query.start, query.end, query.lang, query.dialect)
        return _csv(text)


def _dashboard(db: DbSession, month: date) -> dict[str, object]:
    """Collect one dashboard month.

    Returns:
        The document.
    """
    end = month_end(month)
    facts = Dash(
        month=month,
        rows=spend_between(db, shift_month(month, -_WINDOW), end),
        labels=category_labels(db),
        aside=Aside(
            cetelem_cashback(db, month, end),
            pending_between(db, month, end),
            joint_transfer(db, end),
            dashboard_unexplained(db, month),
        ),
        imports=recent_imports(db),
        merchants=merchants_in(db, month, end),
    )
    return dashboard_document(facts)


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


def _span(start: date, end: date) -> JSONResponse | None:
    """Refuse a period that is reversed or longer than ten years.

    Returns:
        A problem response, or None when the period is usable.
    """
    if not span_ok(start, end):
        return problem(422, "invalid_body", "The body is invalid.")
    return None


def _key_ok(dimension: str, key: str) -> bool:
    """Reject a blank key, and a beneficiary that is not an id.

    Returns:
        True when the series can be read.
    """
    if not key.strip():
        return False
    if dimension != "beneficiary":
        return True
    try:
        UUID(key)
    except ValueError:
        return False
    return True


def _figure(pending: tuple[int, int]) -> dict[str, int]:
    """The pending count and total.

    Returns:
        The figure.
    """
    return {"count": pending[0], "total_minor": pending[1]}


def _csv(text: str) -> Response:
    """A CSV download.

    Returns:
        The response.
    """
    response = StreamingResponse(iter((text,)), media_type="text/csv; charset=utf-8")
    response.headers["content-disposition"] = 'attachment; filename="transactions.csv"'
    return finish(response)
