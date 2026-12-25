"""FastAPI application."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import DataError, SQLAlchemyError
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm import sessionmaker
from starlette.responses import JSONResponse, Response

from moneta.auth.routes import add_auth_routes
from moneta.auth.service import utc_now
from moneta.auth.signed import Clock, Opener, signed_session
from moneta.auth.startup import check_runtime
from moneta.auth.throttle import LoginThrottle
from moneta.errors import problem
from moneta.http import send
from moneta.middleware import BodyLimit, SecurityHeaders, Unhandled
from moneta.models import AppUser
from moneta.routes.accounts import add_account_routes
from moneta.routes.diagnostics import add_diagnostic_routes
from moneta.routes.explain import add_explain_routes
from moneta.routes.import_list import add_import_list_routes
from moneta.routes.imports import add_import_routes
from moneta.routes.members import add_member_routes
from moneta.routes.model import add_model_routes
from moneta.routes.reclassify import add_reclassify_routes
from moneta.routes.reference import add_reference_routes
from moneta.routes.report_extra import add_extra_report_routes
from moneta.routes.reports import add_report_routes
from moneta.routes.rule_probe import add_rule_probe_routes
from moneta.routes.rules import add_rule_routes
from moneta.routes.scopes import add_scope_routes
from moneta.routes.staging import add_staging_routes
from moneta.routes.taxonomy import add_taxonomy_routes
from moneta.routes.templates import add_template_routes
from moneta.routes.transactions import add_transaction_routes
from moneta.schemas.base import StatusView
from moneta.settings import Settings

_MIGRATIONS = Path(__file__).resolve().parents[3] / "api" / "migrations"


def _at_head(db: DbSession) -> bool:
    """Return whether the database revision is the migration head."""
    context = MigrationContext.configure(db.connection())
    script = ScriptDirectory(str(_MIGRATIONS))
    return context.get_current_revision() == script.get_current_head()


def _ready(open_db: Opener, settings: Settings, now: Clock) -> Callable[[Request], Response]:
    """Build the readiness route. It requires a session.

    Returns:
        The readiness endpoint.
    """

    def ready(request: Request) -> Response:
        """Report that the database is reachable and migrated.

        Returns:
            A ready response, or a problem response.
        """
        signed = signed_session(request, open_db, settings, now)
        if isinstance(signed, JSONResponse):
            return signed
        try:
            with open_db() as db:
                db.execute(text("select 1"))
                current = _at_head(db)
        except SQLAlchemyError:
            return problem("database_unavailable")
        if not current:
            return problem("migrations_pending")
        return send(StatusView, {"status": "ready"})

    return ready


def _add_edge(app: FastAPI, settings: Settings) -> None:
    """Wrap the routes. The last one added is the outermost one."""
    app.add_middleware(BodyLimit)
    app.add_middleware(Unhandled)
    app.add_middleware(SecurityHeaders, secure=settings.cookie_secure)


def create_app(
    settings: Settings,
    *,
    throttle: LoginThrottle | None = None,
    now: Clock | None = None,
) -> FastAPI:
    """Build the API. Startup refuses a missing secret or an empty household.

    Returns:
        The FastAPI application.
    """
    clock = utc_now if now is None else now
    limiter = throttle if throttle is not None else LoginThrottle(clock)
    holder: list[sessionmaker[DbSession]] = []

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        """Open the engine, refuse a bad configuration, then close the engine."""
        check_runtime(settings, user_count=1)
        engine = create_engine(settings.database_url, pool_pre_ping=True, hide_parameters=True)
        holder.append(sessionmaker(bind=engine, expire_on_commit=False))
        try:
            with holder[0]() as db:
                user_count = db.scalar(select(func.count()).select_from(AppUser)) or 0
            check_runtime(settings, user_count=user_count)
            yield
        finally:
            engine.dispose()

    def open_db() -> DbSession:
        """Open a session. The lifespan has already built the factory.

        Returns:
            A database session.
        """
        return holder[0]()

    app = FastAPI(
        title="moneta-engine",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    add_auth_routes(app, settings, open_db, limiter, clock)
    add_member_routes(app, settings, open_db, clock)
    add_scope_routes(app, settings, open_db, clock)
    add_account_routes(app, settings, open_db, clock)
    add_taxonomy_routes(app, settings, open_db, clock)
    add_reference_routes(app, settings, open_db, clock)
    add_import_routes(app, settings, open_db, clock)
    add_import_list_routes(app, settings, open_db, clock)
    add_staging_routes(app, settings, open_db, clock)
    add_transaction_routes(app, settings, open_db, clock)
    add_template_routes(app, settings, open_db, clock)
    add_rule_routes(app, settings, open_db, clock)
    add_diagnostic_routes(app, settings, open_db, clock)
    add_reclassify_routes(app, settings, open_db, clock)
    add_rule_probe_routes(app, settings, open_db, clock)
    add_explain_routes(app, settings, open_db, clock)
    add_model_routes(app, settings, open_db, clock)
    add_report_routes(app, settings, open_db, clock)
    add_extra_report_routes(app, settings, open_db, clock)
    app.get("/api/v1/ready", response_model=StatusView)(_ready(open_db, settings, clock))

    _add_edge(app, settings)

    @app.exception_handler(DataError)
    @app.exception_handler(RequestValidationError)
    def invalid_body(_request: Request, _exc: Exception) -> JSONResponse:
        """Hide the details, so a request cannot echo a password or a stored value.

        The database refuses some values the schema lets through, such as a NUL character.

        Returns:
            A problem response.
        """
        return problem("invalid_body")

    return app
