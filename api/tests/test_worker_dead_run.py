"""A dead apply job does not leave its preview waiting for a write that will never come."""

from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, delete, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from auth_support import PHRASE, database_url
from moneta.auth.service import create_user
from moneta.jobs.queue import enqueue
from moneta.jobs.worker import run_once
from moneta.models import AppUser, Job, ReclassifyRun
from worker_support import read_job, wipe_jobs

_NOW = datetime(2024, 7, 1, 12, tzinfo=UTC)


@pytest.fixture(name="db")
def fixture_db() -> Iterator[Session]:
    """A session on an empty queue. The user and the previews are removed afterwards."""
    wipe_jobs()
    engine = create_engine(database_url())
    with Session(engine) as db:
        user = create_user(db, username=f"run{uuid4().hex[:20]}", display_name="R", password=PHRASE)
        db.commit()
        db.info["user"] = user.id
        yield db
        db.rollback()
        db.execute(delete(ReclassifyRun).where(ReclassifyRun.created_by == user.id))
        db.execute(delete(AppUser).where(AppUser.id == user.id))
        db.commit()
    engine.dispose()
    wipe_jobs()


@pytest.mark.parametrize("error", [ValueError("part"), MemoryError()])
def test_a_refused_apply_fails_its_preview(db: Session, error: Exception) -> None:
    """A job that is dead at once takes its preview with it."""
    run_id = _applying(db)
    _queued(db, run_id)

    run_once(db, _NOW, _raising(error))

    assert _status(db, run_id) == "failed"


def test_a_lost_database_fails_the_preview_only_at_the_last_attempt(db: Session) -> None:
    """While the job waits for another try, the preview stays in progress."""
    run_id = _applying(db)
    job_id = _queued(db, run_id)
    lost = _raising(OperationalError("insert", {}, Exception("gone")))
    seen: list[tuple[str, str]] = []

    for attempt in range(3):
        run_once(db, _NOW + timedelta(hours=attempt), lost)
        seen.append((read_job(job_id).status, _status(db, run_id)))

    assert seen == [("queued", "applying"), ("queued", "applying"), ("dead", "failed")]


def test_an_abandoned_last_attempt_fails_its_preview(db: Session) -> None:
    """A worker that was killed for the third time leaves no preview in progress."""
    run_id = _applying(db)
    job_id = _queued(db, run_id)
    _abandon(db, job_id)

    assert run_once(db, _NOW) is None

    assert read_job(job_id).status == "dead"
    assert _status(db, run_id) == "failed"


def test_a_second_acceptance_still_waiting_keeps_the_preview_applying(db: Session) -> None:
    """Another job of the same preview has yet to write its lines."""
    run_id = _applying(db)
    first = _queued(db, run_id)
    later = _queued(db, run_id, "second", _NOW + timedelta(hours=1))

    assert run_once(db, _NOW, _raising(ValueError("part"))) == first

    assert read_job(later).status == "queued"
    assert _status(db, run_id) == "applying"


def test_a_preview_that_was_applied_stays_applied(db: Session) -> None:
    """A late failure of an older job changes nothing that is finished."""
    run_id = _applying(db)
    _queued(db, run_id)
    db.execute(update(ReclassifyRun).where(ReclassifyRun.id == run_id).values(status="applied"))
    db.commit()

    run_once(db, _NOW, _raising(ValueError("part")))

    assert _status(db, run_id) == "applied"


def _applying(db: Session) -> UUID:
    """Store a preview whose write is queued.

    Returns:
        The preview id.
    """
    run = ReclassifyRun(
        kind="ruleset",
        ruleset_version=1,
        filter={},
        status="applying",
        counts={},
        result_hash=b"0",
        created_by=db.info["user"],
    )
    db.add(run)
    db.commit()
    return run.id


def _queued(db: Session, run_id: UUID, lines: str = "first", due: datetime = _NOW) -> UUID:
    """Queue an apply of one preview.

    Returns:
        The job id.
    """
    payload: dict[str, object] = {"run_id": str(run_id), "txn_ids": lines}
    job_id = enqueue(db, "apply_reclassify_run", payload, due).id
    db.commit()
    return job_id


def _abandon(db: Session, job_id: UUID) -> None:
    """Leave the job as a killed worker leaves its third attempt."""
    values = {"status": "running", "attempts": 3, "locked_until": _NOW - timedelta(minutes=1)}
    db.execute(update(Job).where(Job.id == job_id).values(values))
    db.commit()


def _status(db: Session, run_id: UUID) -> str:
    """Read the preview as another request would.

    Returns:
        Its status.
    """
    db.rollback()
    return db.get_one(ReclassifyRun, run_id).status


def _raising(error: Exception) -> Callable[[Session, Job, datetime], None]:
    """Work that raises.

    Returns:
        The work of a job.
    """

    def act(_db: Session, _job: Job, _now: datetime) -> None:
        raise error

    return act
