"""The active model and the retrain queue. A retrain does not register a line."""

from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from fastapi import FastAPI, Request
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from starlette.responses import JSONResponse, Response

from moneta.errors import finish, problem
from moneta.http import Clock, Opener, commit, require_user
from moneta.jobs.queue import enqueue
from moneta.ledger.outcome import Outcome
from moneta.models import Job, ModelRun
from moneta.settings import Settings

_Action = Callable[[DbSession], Outcome]
_TITLES = {"not_found": "Not found.", "conflict": "The request was refused."}


def add_model_routes(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the model and job routes."""

    @app.get("/api/v1/model")
    def read_model(request: Request) -> Response:
        """Return the active run.

        Returns:
            The metrics, or a problem response.
        """
        return _open(request, settings, open_db, now, _active)

    @app.post("/api/v1/model:retrain", status_code=202)
    def queue_retrain(request: Request) -> Response:
        """Queue a retrain. The same queued request is returned again.

        Returns:
            The job, or a problem response.
        """
        return _open(request, settings, open_db, now, lambda db: _queue(db, now()))

    @app.get("/api/v1/jobs/{job_id}")
    def read_job(job_id: UUID, request: Request) -> Response:
        """Return one job's status.

        Returns:
            The job, or a problem response.
        """
        return _open(request, settings, open_db, now, lambda db: _status(db, job_id))


def _active(db: DbSession) -> Outcome:
    """The active model run.

    Returns:
        The document, or not found.
    """
    row = db.scalars(select(ModelRun).where(ModelRun.active.is_(True))).first()
    if row is None:
        return Outcome(404, "not_found", {})
    return Outcome(200, None, _model(row))


def _queue(db: DbSession, now: datetime) -> Outcome:
    """Queue a manual retrain.

    Returns:
        The job document.
    """
    job = enqueue(db, "retrain_model", {"reason": "manual"}, now)
    return Outcome(202, None, _job(job))


def _status(db: DbSession, job_id: UUID) -> Outcome:
    """One job.

    Returns:
        The document, or not found.
    """
    job = db.get(Job, job_id)
    if job is None:
        return Outcome(404, "not_found", {})
    return Outcome(200, None, _job(job))


def _open(
    request: Request,
    settings: Settings,
    open_db: Opener,
    now: Clock,
    action: _Action,
) -> Response:
    """Run one read or queue and commit it.

    Returns:
        The response.
    """
    user = require_user(request, open_db, settings, now)
    if isinstance(user, JSONResponse):
        return user
    return _inside(open_db, action)


def _inside(open_db: Opener, action: _Action) -> Response:
    """Open a session, run the action, and commit.

    Returns:
        The response.
    """
    with open_db() as db:
        return _sent(db, action(db))


def _sent(db: DbSession, outcome: Outcome) -> Response:
    """Commit a success. A refusal rolls back.

    Returns:
        The response.
    """
    if outcome.code is not None:
        db.rollback()
        title = _TITLES.get(outcome.code, "The request was refused.")
        return problem(outcome.status, outcome.code, title)
    if commit(db) is not None:
        return problem(409, "conflict", _TITLES["conflict"])
    return finish(JSONResponse(outcome.body, status_code=outcome.status))


def _model(row: ModelRun) -> dict[str, object]:
    """Copy an active run.

    Returns:
        The JSON object.
    """
    return {
        "id": str(row.id),
        "version": row.version,
        "trained_at": row.trained_at.isoformat(),
        "n_samples": row.n_samples,
        "metrics": dict(row.metrics),
        "thresholds": dict(row.thresholds),
        "active": row.active,
    }


def _job(job: Job) -> dict[str, object]:
    """Copy a job. The payload stays on the row.

    Returns:
        The JSON object.
    """
    return {
        "id": str(job.id),
        "kind": job.kind,
        "status": job.status,
        "attempts": job.attempts,
        "run_after": job.run_after.isoformat(),
        "last_error_code": job.last_error_code,
    }
