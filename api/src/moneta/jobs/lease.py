"""Who holds a job. A claim has a token, and only its holder may write the result."""

from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import ColumnElement, and_, or_, select, update
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import Session as DbSession

from moneta.models import Job
from moneta.runs.abandon import abandon

LEASE = timedelta(minutes=2)


class LeaseLost(Exception):
    """Another worker holds the job now, so this one must write nothing more."""


def claim(db: DbSession, now: datetime) -> Job | None:
    """Take the next due job in a transaction of its own.

    A job whose holder stopped renewing is due again. At its last attempt it is dead.

    Args:
        db: A session with nothing to roll back. This function commits it.
        now: The current time.

    Returns:
        A copy of the job that no session tracks, so it keeps the token of this claim.
    """
    while True:
        job = _due(db, now)
        if job is None:
            db.commit()
            return None
        if job.status == "running" and job.attempts >= job.max_attempts:
            _bury(job, now, "lease_expired")
            abandon(db, job)
            db.commit()
            continue
        job.status = "running"
        job.attempts += 1
        job.claim_token = uuid4()
        job.locked_until = now + LEASE
        held = Job(
            id=job.id,
            kind=job.kind,
            payload=job.payload,
            attempts=job.attempts,
            max_attempts=job.max_attempts,
            claim_token=job.claim_token,
        )
        db.commit()
        return held


def finish(db: DbSession, job: Job, now: datetime) -> bool:
    """Mark the job done, as the last statement of its result transaction.

    Args:
        db: The session that holds the result.
        job: The claimed job.
        now: The current time.

    Returns:
        False when the claim is gone. The caller rolls the result back.
    """
    return _set(
        db,
        job,
        status="done",
        finished_at=now,
        locked_until=None,
        last_error_code=None,
    )


def extend(db: DbSession, job: Job, until: datetime) -> bool:
    """Renew the claim.

    Args:
        db: A session other than the one that does the work.
        job: The claimed job.
        until: The new end of the claim.

    Returns:
        False when the claim is gone.
    """
    return _set(db, job, locked_until=until)


def hold(db: DbSession, job: Job) -> None:
    """Lock the job before a long job writes its next part.

    Args:
        db: The session that does the work.
        job: The claimed job. A job that was never claimed has nothing to check.

    Raises:
        LeaseLost: Another worker holds the job now.
    """
    if job.claim_token is None:
        return
    if db.scalar(select(Job.id).where(_owned(job)).with_for_update()) is None:
        raise LeaseLost


def fail(db: DbSession, job: Job, now: datetime, error: Exception) -> str:
    """Record why the job failed, after the result was rolled back.

    A lost database is tried again with a growing delay. Anything else is dead at once. A dead
    apply job closes its preview in the same transaction.

    Args:
        db: A session with nothing to roll back. The caller commits.
        job: The claimed job.
        now: The current time.
        error: What the job raised.

    Returns:
        The stored error code. It is a fixed word and holds no data.
    """
    if not _transient(error):
        return _dead(db, job, now, "rejected" if isinstance(error, ValueError) else "failed")
    if job.attempts >= job.max_attempts:
        return _dead(db, job, now, "transport")
    _set(
        db,
        job,
        status="queued",
        run_after=now + timedelta(seconds=1 << job.attempts),
        locked_until=None,
        last_error_code="transport",
        # A newer job may wait under this key, and only one queued row may have it.
        dedupe_key=None,
    )
    return "transport"


def release(db: DbSession, job: Job) -> None:
    """Give a job back when the worker stops. The attempt does not count.

    Args:
        db: A session with nothing to roll back. The caller commits.
        job: The claimed job.
    """
    _set(
        db,
        job,
        status="queued",
        attempts=job.attempts - 1,
        locked_until=None,
        dedupe_key=None,
    )


def _dead(db: DbSession, job: Job, now: datetime, code: str) -> str:
    """Mark a claimed job that will not run again, when this claim still holds it.

    Returns:
        The stored error code.
    """
    if _set(db, job, status="dead", finished_at=now, locked_until=None, last_error_code=code):
        abandon(db, job)
    return code


def _transient(error: Exception) -> bool:
    """Return whether the database, and not the job, failed."""
    if isinstance(error, OperationalError):
        return True
    return isinstance(error, DBAPIError) and error.connection_invalidated


def _due(db: DbSession, now: datetime) -> Job | None:
    """Lock the next due job, skipping the ones another transaction holds.

    Returns:
        The job, or None.
    """
    waiting = and_(Job.status == "queued", Job.run_after <= now)
    abandoned = and_(Job.status == "running", Job.locked_until < now)
    stmt = (
        select(Job)
        .where(or_(waiting, abandoned))
        .order_by(Job.run_after, Job.id)
        .limit(1)
        .with_for_update(skip_locked=True)
        .execution_options(populate_existing=True)
    )
    return db.scalars(stmt).first()


def _bury(job: Job, now: datetime, code: str) -> None:
    """Mark a job that will not run again."""
    job.status = "dead"
    job.last_error_code = code
    job.locked_until = None
    job.finished_at = now


def _owned(job: Job) -> ColumnElement[bool]:
    """The row of this claim.

    Returns:
        The condition on id, token, and state.
    """
    return and_(Job.id == job.id, Job.claim_token == job.claim_token, Job.status == "running")


def _set(db: DbSession, job: Job, **values: object) -> bool:
    """Change the job when this claim still holds it.

    Returns:
        Whether it did.
    """
    stmt = update(Job).where(_owned(job)).values(values).returning(Job.id)
    return db.scalar(stmt) is not None
