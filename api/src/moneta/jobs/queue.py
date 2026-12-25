"""Queue a job once. A waiting job is joined, and its row stays locked until the caller commits.

The lock is what keeps a change from being lost: the worker skips a locked row, so it cannot run
the job and read the data before the change that asked for it is there.
"""

from datetime import datetime
from hashlib import sha256

from sqlalchemy import func, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session as DbSession

from moneta.models import Job

_SUBJECTS = {
    "reclassify_staging": "batch_id",
    "recompute_links": "batch_id",
    "retrain_model": "reason",
}
_APPLY = "apply_reclassify_run"
_WAITING = text("status = 'queued'")


def enqueue(
    db: DbSession,
    kind: str,
    payload: dict[str, object],
    when: datetime,
    *,
    later: bool = False,
) -> Job:
    """Insert the job, or join the one that waits under the same key.

    Args:
        db: The session of the change that needs the job.
        kind: The job kind.
        payload: Ids and short words. It replaces the payload of a waiting job.
        when: The earliest time the job may run.
        later: Keep the later of the two times, for a debounce. Otherwise the earlier one.

    Returns:
        The queued job.
    """
    db.flush()
    stmt = insert(Job).values(
        kind=kind,
        payload=payload,
        status="queued",
        attempts=0,
        max_attempts=3,
        run_after=when,
        dedupe_key=dedupe_key(kind, payload),
    )
    pick = func.greatest if later else func.least
    joined = stmt.on_conflict_do_update(
        index_elements=[Job.dedupe_key],
        index_where=_WAITING,
        set_={
            "run_after": pick(Job.run_after, stmt.excluded.run_after),
            "payload": stmt.excluded.payload,
        },
    ).returning(Job)
    return db.scalars(joined, execution_options={"populate_existing": True}).one()


def dedupe_key(kind: str, payload: dict[str, object]) -> str:
    """Name the work, so that two requests for it become one job.

    Args:
        kind: The job kind.
        payload: The payload of the job.

    Returns:
        The key. An apply names its accepted lines too, so a second choice is not dropped.
    """
    if payload.get("reason") == "nightly" and "day" in payload:
        return f"nightly:{payload['day']}:{kind}"
    if kind == _APPLY:
        chosen = sha256(str(payload.get("txn_ids")).encode()).hexdigest()
        return f"{kind}:{payload.get('run_id')}:{chosen}"
    subject = payload.get(_SUBJECTS.get(kind, ""))
    return kind if subject is None else f"{kind}:{subject}"


def push_back(db: DbSession, kind: str, payload: dict[str, object], when: datetime) -> bool:
    """Move the waiting job to a later time. A debounce uses this to wait out another confirm.

    Args:
        db: The session of the change.
        kind: The job kind.
        payload: The payload that names the job.
        when: The new earliest time. An earlier one changes nothing.

    Returns:
        Whether a job was waiting.
    """
    stmt = (
        update(Job)
        .where(Job.dedupe_key == dedupe_key(kind, payload), Job.status == "queued")
        .values(run_after=func.greatest(Job.run_after, when))
        .returning(Job.id)
    )
    return db.scalar(stmt) is not None


def postpone(job: Job, when: datetime) -> None:
    """Set the time of a job that the caller holds."""
    job.run_after = when
