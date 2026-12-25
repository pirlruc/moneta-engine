"""The inbox routes of an import: upload, revert, and refresh."""

from uuid import UUID

from fastapi import FastAPI, Request
from starlette.responses import JSONResponse, Response

from moneta.errors import finish, problem
from moneta.http import Clock, Opener, commit, require_user
from moneta.jobs.refresh import refresh_batch
from moneta.routes.upload import add_upload_route
from moneta.settings import Settings
from moneta.staging.revert import revert_batch
from moneta_ingest.bankinter_xls import install as install_xls
from moneta_ingest.cetelem_pdf import install as install_pdf
from moneta_ingest.generic_csv import parse_bankinter_csv
from moneta_ingest.registry import register
from moneta_ingest.sniff import FileKind

_REFUSALS = {
    "missing": (404, "not_found", "Not found."),
    "edited": (409, "edited_after_confirm", "A confirmed line was edited."),
}


def add_import_routes(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the import routes. They do not register a ledger line."""
    install_xls()
    install_pdf()
    register(FileKind.CSV, parse_bankinter_csv)
    add_upload_route(app, settings, open_db, now)
    _add_revert(app, settings, open_db, now)
    _add_reclassify(app, settings, open_db, now)


def _add_revert(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the revert route."""

    @app.post("/api/v1/imports/{batch_id}:revert")
    def revert(batch_id: UUID, request: Request, force: bool = False) -> Response:
        """Discard the inbox rows and this batch's registered lines.

        Returns:
            The reverted batch with what changed elsewhere, or a refusal.
        """
        if isinstance(user := require_user(request, open_db, settings, now), JSONResponse):
            return user
        del user
        with open_db() as db:
            result = revert_batch(db, batch_id, force=force, now=now())
            if isinstance(result, str):
                return problem(*_REFUSALS[result])
            refused = commit(db)
        if refused is not None:
            return problem(409, "conflict", "That value is already in use.")
        body = {
            "id": str(batch_id),
            "status": "reverted",
            "unlinked_count": result.unlinked,
            "reopened_count": result.reopened,
        }
        return finish(JSONResponse(body))


def _add_reclassify(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the inbox refresh. It does not register a line."""

    @app.post("/api/v1/imports/{batch_id}:reclassify")
    def reclassify(batch_id: UUID, request: Request) -> Response:
        """Recompute pending proposals the person has not edited.

        Returns:
            How many rows changed, or a missing batch.
        """
        signed = require_user(request, open_db, settings, now)
        if isinstance(signed, JSONResponse):
            return signed
        with open_db() as db:
            updated = refresh_batch(db, batch_id)
            if updated is None:
                return problem(404, "not_found", "Not found.")
            refused = commit(db)
        if refused is not None:
            return problem(409, "conflict", "That value is already in use.")
        return finish(JSONResponse({"updated": updated}))
