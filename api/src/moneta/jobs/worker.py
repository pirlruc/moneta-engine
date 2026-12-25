"""Claim one due job. Transport errors wait. Anything else is dead."""

from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.diagnostics import run_lint
from moneta.jobs.memory import loaded
from moneta.jobs.merchants import recompute
from moneta.jobs.refresh import refresh_batch
from moneta.jobs.retrain import retrain
from moneta.jobs.schedule import schedule_nightly
from moneta.jobs.suggest import run_suggest
from moneta.models import Job, ModelRun
from moneta.reading import uuid_of
from moneta.runs.perform import perform
from moneta.runs.prune import prune_runs

_LEASE = timedelta(minutes=5)
_Act = Callable[[DbSession, Job, datetime], None]


def run_once(db: DbSession, now: datetime, act: _Act | None = None) -> UUID | None:
    """Schedule the nightly retrain, prune old previews, and run one due job.

    Returns:
        The job id, or None when nothing was due.
    """
    schedule_nightly(db, now)
    prune_runs(db, now)
    _warmup(db, now)
    job = _claim(db, now)
    if job is None:
        return None
    try:
        (retrain_job if act is None else act)(db, job, now)
    except OperationalError as exc:
        return _transport(db, job.id, now, exc)
    except ValueError:
        _reject(job)
        return job.id
    _finish(job)
    return job.id


def retrain_job(db: DbSession, job: Job, now: datetime) -> None:
    """Run one known job. Any other kind is refused.

    Raises:
        ValueError: The kind is not one this worker runs.
    """
    if job.kind == "retrain_model":
        retrain(db, now)
        return
    if job.kind == "reclassify_staging":
        _reclassify(db, job)
        return
    if job.kind == "apply_reclassify_run":
        perform(db, job, now)
        return
    if _diagnostic(db, job, now):
        return
    message = job.kind
    raise ValueError(message)


def _diagnostic(db: DbSession, job: Job, now: datetime) -> bool:
    """Run a lint, suggestion, or merchant-key job.

    Returns:
        True when this worker handled the kind.
    """
    if job.kind == "lint_rules":
        run_lint(db, now)
        return True
    if job.kind == "suggest_rules":
        run_suggest(db, now)
        return True
    if job.kind == "recompute_merchant_keys":
        recompute(db)
        return True
    return False


def _reclassify(db: DbSession, job: Job) -> None:
    """Refresh one batch. A missing id is refused.

    Raises:
        ValueError: The payload has no batch.
    """
    batch_id = uuid_of(job.payload.get("batch_id"))
    if batch_id is None:
        message = job.kind
        raise ValueError(message)
    refresh_batch(db, batch_id)


def backoff(job: Job, now: datetime) -> None:
    """Count a transport failure. The third one is dead; the earlier ones wait."""
    job.attempts += 1
    job.last_error_code = "transport"
    job.locked_until = None
    if job.attempts >= job.max_attempts:
        job.status = "dead"
        return
    job.status = "queued"
    job.run_after = now + timedelta(seconds=1 << job.attempts)


def _warmup(db: DbSession, now: datetime) -> None:
    """Retrain when the active version is not in this process."""
    stmt = select(ModelRun).where(ModelRun.active.is_(True))
    active = db.scalars(stmt).first()
    if active is None or loaded(active.version):
        return
    retrain(db, now)


def _claim(db: DbSession, now: datetime) -> Job | None:
    """Lock the next due job.

    Returns:
        The job, or None.
    """
    expired = (Job.status == "running") & (Job.locked_until < now)
    stmt = (
        select(Job)
        .where(Job.run_after <= now, or_(Job.status == "queued", expired))
        .order_by(Job.run_after, Job.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    job = db.scalars(stmt).first()
    if job is None:
        return None
    job.status = "running"
    job.locked_until = now + _LEASE
    db.flush()
    return job


def _transport(db: DbSession, job_id: UUID, now: datetime, _exc: OperationalError) -> UUID:
    """Reload the job after a dead transaction and apply the backoff.

    Returns:
        The job id.
    """
    db.rollback()
    job = db.get(Job, job_id)
    if job is not None:
        backoff(job, now)
    return job_id


def _reject(job: Job) -> None:
    """A kind this worker does not run is dead on the first attempt."""
    job.attempts += 1
    job.status = "dead"
    job.last_error_code = "rejected"


def _finish(job: Job) -> None:
    """Mark a completed job. The attempt counts."""
    job.attempts += 1
    job.status = "done"
    job.last_error_code = None
    job.locked_until = None
