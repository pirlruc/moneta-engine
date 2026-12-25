"""When a retrain is due. The clock is passed in so a test can move it."""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy.orm import Session as DbSession

from moneta.jobs.queue import enqueue, find_queued, postpone
from moneta.jobs.suggest import queue_suggest
from moneta.models import ImportBatch, Setting

_COUNTER = "confirmations_since_retrain"
_EVERY = 20
_WAIT = timedelta(seconds=60)
_KIND = "retrain_model"


def after_confirm(db: DbSession, now: datetime, count: int, batch_ids: set[UUID]) -> None:
    """Queue a retrain when a batch is finished, and count lines toward the debounce.

    The counter is a setting, so it is written before any job.
    """
    if count > 0:
        _note(db, now, count)
    if _finished(db, batch_ids):
        enqueue(db, _KIND, {"reason": "batch_done"}, now)
        queue_suggest(db, now, "batch_done")


def schedule_nightly(db: DbSession, now: datetime) -> None:
    """Queue the 03:00 UTC retrain once per day."""
    if now.hour != 3 or now.minute != 0:
        return
    day = now.date().isoformat()
    enqueue(db, _KIND, {"reason": "nightly", "day": day}, now)
    enqueue(db, "lint_rules", {"reason": "nightly", "day": day}, now)
    queue_suggest(db, now, "nightly")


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
    waiting = find_queued(db, _KIND, payload)
    if waiting is not None:
        postpone(waiting, now + _WAIT)
        _store(db, 0)
        return
    if total < _EVERY:
        return
    enqueue(db, _KIND, payload, now + _WAIT)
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
