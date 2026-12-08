"""Queue a job once. The same kind and payload stay one queued row."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.models import Job


def enqueue(db: DbSession, kind: str, payload: dict[str, object], when: datetime) -> Job:
    """Return the queued job for this payload, creating it when none is waiting.

    Returns:
        The queued job.
    """
    waiting = find_queued(db, kind, payload)
    if waiting is not None:
        return waiting
    job = Job(
        kind=kind,
        payload=payload,
        status="queued",
        attempts=0,
        max_attempts=3,
        run_after=when,
    )
    db.add(job)
    db.flush()
    return job


def find_queued(db: DbSession, kind: str, payload: dict[str, object]) -> Job | None:
    """Find a queued job with this kind and payload.

    Returns:
        The job, or None.
    """
    stmt = select(Job).where(Job.kind == kind, Job.status == "queued", Job.payload == payload)
    return db.scalars(stmt).first()


def postpone(job: Job, when: datetime) -> None:
    """Move a queued job later. A debounce uses this to wait out another confirm."""
    job.run_after = when
