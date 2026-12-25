"""Upload a file into the inbox, and discard that batch."""

import hashlib
from pathlib import PurePosixPath
from uuid import UUID

from fastapi import FastAPI, Request
from sqlalchemy.orm import Session as DbSession
from starlette.responses import JSONResponse, Response

from moneta.errors import finish, problem
from moneta.http import Clock, Opener, commit, require_user
from moneta.jobs.refresh import refresh_batch
from moneta.models import Account
from moneta.settings import Settings
from moneta.staging.receive import form_fields, limited_body
from moneta.staging.revert import revert_batch
from moneta.staging.stage import StagedBatch, Upload, existing_batch, stage_file
from moneta_contracts.api import Problem
from moneta_contracts.errors import FieldError
from moneta_contracts.statements import ParsedStatement
from moneta_ingest.bankinter_xls import install as install_xls
from moneta_ingest.cetelem_pdf import install as install_pdf
from moneta_ingest.errors import ParseError
from moneta_ingest.generic_csv import parse_bankinter_csv
from moneta_ingest.registry import parser_for, register
from moneta_ingest.sandbox import run_parser
from moneta_ingest.sniff import MAX_UPLOAD_BYTES, FileKind, sniff

_CAP = MAX_UPLOAD_BYTES
_REFUSALS = {
    "missing": (404, "not_found", "Not found."),
    "edited": (409, "edited_after_confirm", "A confirmed line was edited."),
}


def add_import_routes(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the import routes. They do not register a ledger line."""
    install_xls()
    install_pdf()
    register(FileKind.CSV, parse_bankinter_csv)
    _add_upload(app, settings, open_db, now)
    _add_revert(app, settings, open_db, now)
    _add_reclassify(app, settings, open_db, now)


def _add_upload(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the upload route."""

    @app.post("/api/v1/imports", status_code=201)
    async def upload(request: Request) -> Response:
        """Stage one file. The ledger is unchanged.

        Returns:
            The batch counts, or a problem response.
        """
        if isinstance(user := require_user(request, open_db, settings, now), JSONResponse):
            return user
        body = await limited_body(request, _CAP)
        if isinstance(body, JSONResponse):
            return body
        return _stored(open_db, UUID(user.id), body, request.headers.get("content-type", ""), now)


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


def _stored(open_db: Opener, user_id: UUID, body: bytes, content_type: str, now: Clock) -> Response:
    """Parse the file and insert the inbox rows.

    Returns:
        The batch, or a problem response.
    """
    fields = form_fields(content_type, body)
    upload = None if fields is None else _upload(fields)
    if upload is None:
        return problem(422, "invalid_body", "The upload is invalid.")
    account_id, name, data = upload
    if len(data) > _CAP:
        return problem(413, "body_too_large", "The body is too large.")
    with open_db() as db:
        return _insert(db, user_id, (account_id, name, data), now)


def _insert(
    db: DbSession,
    user_id: UUID,
    file: tuple[UUID, str, bytes],
    now: Clock,
) -> Response:
    """Insert the inbox rows for a parsed file.

    Returns:
        The batch, or a problem response.
    """
    account_id, name, data = file
    account = db.get(Account, account_id)
    if account is None or account.default_scope_id is None:
        return problem(422, "scope_required", "The account needs a default scope.")
    parsed = _statement(data)
    if isinstance(parsed, ParseError):
        return problem(422, parsed.code, "The file could not be parsed.")
    prior = existing_batch(db, account.id, _digest(data))
    if prior is not None:
        return _duplicate(prior)
    staged = stage_file(db, account, user_id, Upload(name, parsed.parser, data, parsed), now())
    return _saved(db, account.id, data, staged)


def _saved(db: DbSession, account_id: UUID, data: bytes, staged: StagedBatch) -> Response:
    """Commit the batch, or report the file that won the race.

    Returns:
        The batch, or a conflict.
    """
    refused = commit(db)
    if refused is None:
        return finish(JSONResponse(_view(staged), status_code=201))
    found = existing_batch(db, account_id, _digest(data))
    if found is None:
        return problem(409, "conflict", "Conflict.")
    return _duplicate(found)


def _upload(fields: dict[str, tuple[str, bytes]]) -> tuple[UUID, str, bytes] | None:
    """Read the account and the file part.

    Returns:
        The account id, file name, and bytes, or None.
    """
    account = fields.get("account_id")
    file = fields.get("file")
    if account is None or file is None:
        return None
    try:
        account_id = UUID(account[1].decode().strip())
    except ValueError:
        return None
    return account_id, _name(file[0]), file[1]


def _statement(data: bytes) -> ParsedStatement | ParseError:
    """Sniff and parse. The child process does not write a row.

    Returns:
        The statement, or the parse error.
    """
    try:
        kind = sniff(data)
        parser = parser_for(kind)
        if parser is None:
            return ParseError("unsupported_type")
        return run_parser(parser, data)
    except ParseError as exc:
        return exc


def _duplicate(batch_id: UUID) -> JSONResponse:
    """Report the batch that already holds this file.

    Returns:
        The 409 response.
    """
    body = Problem(
        title="This file was already imported.",
        status=409,
        code="already_imported",
        errors=[FieldError(pointer="/batch_id", code="already_imported", message=str(batch_id))],
    )
    return finish(
        JSONResponse(body.model_dump(), status_code=409, media_type="application/problem+json")
    )


def _view(batch: StagedBatch) -> dict[str, object]:
    """Copy the public batch counts.

    Returns:
        The response document.
    """
    return {
        "id": str(batch.id),
        "status": "open",
        "pending": batch.pending,
        "skipped": batch.skipped,
        "possible_duplicates": batch.possible_duplicates,
    }


def _name(raw: str) -> str:
    """Keep the last path segment of the uploaded name.

    Returns:
        A short file name.
    """
    cleaned = PurePosixPath(raw.replace("\\", "/")).name.strip()
    return cleaned[:200] or "upload"


def _digest(data: bytes) -> bytes:
    """Hash the upload. The bytes themselves are not stored.

    Returns:
        The SHA-256 digest.
    """
    return hashlib.sha256(data).digest()
