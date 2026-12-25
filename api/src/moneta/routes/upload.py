"""Upload a file into the inbox. Parsing and the database run off the event loop."""

import hashlib
from dataclasses import dataclass
from uuid import UUID

import anyio
from fastapi import FastAPI, Request
from sqlalchemy.exc import IntegrityError
from starlette.responses import JSONResponse, Response

from moneta.errors import finish, problem
from moneta.http import Clock, Opener, require_user
from moneta.locks import lock_account
from moneta.models import Account
from moneta.settings import Settings
from moneta.staging.receive import UploadGate, read_form
from moneta.staging.stage import StagedBatch, Upload, existing_batch, stage_file
from moneta_contracts.api import Problem
from moneta_contracts.errors import FieldError
from moneta_contracts.statements import ParsedStatement
from moneta_ingest.errors import ParseError, SandboxError
from moneta_ingest.registry import parser_for
from moneta_ingest.sandbox import run_parser
from moneta_ingest.sniff import sniff

# The client left before the answer, so nobody reads this status.
_GONE = 499


@dataclass(frozen=True)
class _Intake:
    """What the upload route needs after it has read the form."""

    open_db: Opener
    now: Clock
    gate: UploadGate


def add_upload_route(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the upload route and the gate of this application."""
    gate = UploadGate()
    app.state.uploads = gate
    intake = _Intake(open_db, now, gate)

    @app.post("/api/v1/imports", status_code=201)
    async def upload(request: Request) -> Response:
        """Stage one file. The ledger is unchanged.

        Returns:
            The batch counts, or a problem response.
        """
        user = await anyio.to_thread.run_sync(
            require_user, request, open_db, settings, now, limiter=gate.database
        )
        if isinstance(user, JSONResponse):
            return user
        with gate.place() as admitted:
            if not admitted:
                return _busy()
            form = await read_form(request)
            if isinstance(form, JSONResponse):
                return form
            return await _import(request, intake, UUID(user.id), form)


async def _import(
    request: Request, intake: _Intake, user_id: UUID, file: tuple[UUID, str, bytes]
) -> Response:
    """Check, parse, and stage one file. No transaction is open during the parse.

    Returns:
        The batch, or a problem response.
    """
    account_id, _file_name, data = file
    refused = await anyio.to_thread.run_sync(
        _early_refusal, intake, account_id, data, limiter=intake.gate.database
    )
    if refused is not None:
        return refused
    parsed = await parse_in_slot(request, intake.gate, data)
    if isinstance(parsed, Response):
        return parsed
    return await anyio.to_thread.run_sync(
        _stage, intake, user_id, file, parsed, limiter=intake.gate.database
    )


async def parse_in_slot(
    request: Request, gate: UploadGate, data: bytes
) -> ParsedStatement | Response:
    """Wait for a parser slot, then parse in a thread.

    A client that left while waiting is not parsed for. Once the parse starts it runs to the
    end, and the file is stored: a retry is told which batch holds it.

    Returns:
        The statement, or a problem response.
    """
    async with gate.slot() as held:
        if not held:
            return _busy()
        if await request.is_disconnected():
            return Response(status_code=_GONE)
        return await anyio.to_thread.run_sync(_statement, data, limiter=gate.parsing)


def _statement(data: bytes) -> ParsedStatement | JSONResponse:
    """Sniff and parse. The child process does not write a row.

    Returns:
        The statement, or a problem response.
    """
    try:
        parser = parser_for(sniff(data))
        if parser is not None:
            return run_parser(parser, data)
        code = "unsupported_type"
    except ParseError as exc:
        code = exc.code
    except SandboxError:
        return problem(503, "parser_unavailable", "The file could not be read now.")
    return problem(422, code, "The file could not be parsed.")


def _early_refusal(intake: _Intake, account_id: UUID, data: bytes) -> JSONResponse | None:
    """Refuse what needs no parse: an unusable account, or a file already stored.

    Returns:
        The problem response, or None.
    """
    with intake.open_db() as db:
        account = db.get(Account, account_id)
        if account is None or account.default_scope_id is None:
            return _unscoped()
        prior = existing_batch(db, account_id, _digest(data))
    return None if prior is None else _duplicate(prior)


def _stage(
    intake: _Intake, user_id: UUID, file: tuple[UUID, str, bytes], parsed: ParsedStatement
) -> Response:
    """Insert the inbox rows in one transaction that holds the account.

    The lock is taken first, so the file is compared with every upload committed before it.

    Returns:
        The batch, or a problem response.
    """
    account_id, name, data = file
    digest = _digest(data)
    with intake.open_db() as db:
        try:
            account = lock_account(db, account_id)
            if account is None or account.default_scope_id is None:
                return _unscoped()
            prior = existing_batch(db, account_id, digest)
            if prior is not None:
                return _duplicate(prior)
            upload = Upload(name, parsed.parser, data, parsed)
            staged = stage_file(db, account, user_id, upload, intake.now())
            db.commit()
        except IntegrityError:
            db.rollback()
            found = existing_batch(db, account_id, digest)
            if found is None:
                return problem(409, "conflict", "Conflict.")
            return _duplicate(found)
    return finish(JSONResponse(_view(staged), status_code=201))


def _busy() -> JSONResponse:
    """Tell the client to come back.

    Returns:
        The 503 problem.
    """
    return problem(503, "busy", "Too many uploads are in progress.", retry_after=10)


def _unscoped() -> JSONResponse:
    """Refuse an account that cannot take lines.

    Returns:
        The 422 problem.
    """
    return problem(422, "scope_required", "The account needs a default scope.")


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


def _digest(data: bytes) -> bytes:
    """Hash the upload. The bytes themselves are not stored.

    Returns:
        The SHA-256 digest.
    """
    return hashlib.sha256(data).digest()
