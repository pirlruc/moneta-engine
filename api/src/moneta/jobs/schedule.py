"""When a retrain is due. The clock is passed in so a test can move it."""

from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.queue import enqueue, push_back
from moneta.jobs.suggest import queue_suggest
from moneta.models import ImportBatch, Setting

_COUNTER = "confirmations_since_retrain"
_EVERY = 20
_WAIT = timedelta(seconds=60)
_KIND = "retrain_model"
_NIGHT = "worker.nightly_last"
_DUE = time(3, tzinfo=UTC)


def after_confirm(db: DbSession, now: datetime, count: int, batch_ids: set[UUID]) -> None:
    """Queue a retrain when a batch is finished, and count lines toward the debounce.

    The counter is a setting, so it is written before any job.
    """
    if count > 0:
        _note(db, now, count)
    if _finished(db, batch_ids):
        enqueue(db, _KIND, {"reason": "batch_done"}, now)
        queue_suggest(db, now, "batch_done")


def schedule_nightly(db: DbSession, now: datetime) -> bool:
    """Queue the nightly jobs once for each day, at the first call after 03:00 UTC.

    The day is stored in the same transaction as the jobs, so a worker that was off or busy at
    03:00 runs the night once when it is back.

    Args:
        db: The session. The caller commits.
        now: The current time, in UTC.

    Returns:
        Whether this call claimed the night.
    """
    day = now.date()
    if now < datetime.combine(day, _DUE) or not _claim_night(db, day):
        return False
    stamp: dict[str, object] = {"reason": "nightly", "day": day.isoformat()}
    enqueue(db, "lint_rules", stamp, now)
    enqueue(db, _KIND, stamp, now)
    queue_suggest(db, now, "nightly")
    return True


def _claim_night(db: DbSession, day: date) -> bool:
    """Lock the stored day and move it to this one.

    Returns:
        False when the day is already stored.
    """
    empty = insert(Setting).values(key=_NIGHT, value="")
    db.scalar(empty.on_conflict_do_nothing(index_elements=[Setting.key]).returning(Setting.key))
    stmt = select(Setting).where(Setting.key == _NIGHT).with_for_update()
    stored = db.scalars(stmt.execution_options(populate_existing=True)).one()
    if str(stored.value) >= day.isoformat():
        return False
    stored.value = day.isoformat()
    db.flush()
    return True


def _finished(db: DbSession, batch_ids: set[UUID]) -> bool:
    """Return whether one of these batches has just become done."""
    for batch_id in batch_ids:
        batch = db.get(ImportBatch, batch_id)
        if batch is not None and batch.status == "done":
            return True
    return False


def _note(db: DbSession, now: datetime, count: int) -> None:
    """Count confirmations. Every 20th waits 60 seconds, and a new one resets that wait."""
    total = _bump(db, count)
    payload: dict[str, object] = {"reason": "confirmations"}
    if push_back(db, _KIND, payload, now + _WAIT):
        _store(db, 0)
        return
    if total < _EVERY:
        return
    enqueue(db, _KIND, payload, now + _WAIT, later=True)
    _store(db, 0)


def _bump(db: DbSession, count: int) -> int:
    """Add confirmations to the stored counter.

    Returns:
        The new total.
    """
    total = _read(db) + count
    _store(db, total)
    return total


def _read(db: DbSession) -> int:
    """Return the stored confirmation count.

    Returns:
        The count, or zero when the setting is missing.
    """
    row = db.get(Setting, _COUNTER)
    if row is None:
        return 0
    value = row.value
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value


def _store(db: DbSession, count: int) -> None:
    """Write the confirmation count."""
    row = db.get(Setting, _COUNTER)
    if row is None:
        db.add(Setting(key=_COUNTER, value=count))
        return
    row.value = count
