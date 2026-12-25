"""A claim is visible, a result is fenced, and a failure never stops the worker."""

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from auth_support import database_url
from moneta.jobs.queue import enqueue
from moneta.jobs.worker import run_once
from moneta.models import Job, Setting
from worker_support import Rival, read_job, wipe_jobs

_NOW = datetime(2024, 7, 1, 12, tzinfo=UTC)
_MARK = "worker-test-marker"


class _Killed(BaseException):
    """What a killed process looks like to the database: nothing after this runs."""


@pytest.fixture(name="db")
def fixture_db() -> Iterator[Session]:
    """A session on an empty queue."""
    wipe_jobs()
    engine = create_engine(database_url())
    with Session(engine) as db:
        yield db
    engine.dispose()
    wipe_jobs()


def test_a_claim_is_visible_while_the_job_runs(db: Session) -> None:
    """Another connection sees who holds the job and until when."""
    job_id = _queued(db)
    seen: list[Job] = []

    run_once(db, _NOW, lambda _db, _job, _now: seen.append(read_job(job_id)))

    assert seen[0].status == "running"
    assert seen[0].attempts == 1
    assert seen[0].locked_until == _NOW + timedelta(minutes=2)
    done = read_job(job_id)
    assert (done.status, done.finished_at, done.locked_until) == ("done", _NOW, None)


def test_a_killed_job_is_retried_and_is_dead_after_the_third_attempt(db: Session) -> None:
    """Each claim counts, so a job that kills its worker does not loop for ever."""
    job_id = _queued(db)
    moment = _NOW
    for attempt in (1, 2, 3):
        with pytest.raises(_Killed):
            run_once(db, moment, _kill)
        db.rollback()
        assert read_job(job_id).status == "running"
        assert read_job(job_id).attempts == attempt
        moment += timedelta(minutes=3)

    assert run_once(db, moment, _kill) is None
    db.rollback()

    dead = read_job(job_id)
    assert (dead.status, dead.attempts, dead.last_error_code) == ("dead", 3, "lease_expired")
    assert dead.finished_at == moment


@pytest.mark.parametrize("error", [IntegrityError("insert", {}, Exception("x")), MemoryError()])
def test_one_bad_job_does_not_stop_the_worker(
    db: Session, error: Exception, capsys: pytest.CaptureFixture[str]
) -> None:
    """Whatever a job raises, the worker records it and goes on."""
    job_id = _queued(db)

    def fail(_db: Session, _job: Job, _now: datetime) -> None:
        raise error

    assert run_once(db, _NOW, fail) == job_id

    dead = read_job(job_id)
    assert (dead.status, dead.last_error_code) == ("dead", "failed")
    assert json.loads(capsys.readouterr().err) == {
        "event": "job_failed",
        "id": str(job_id),
        "kind": dead.kind,
        "code": "failed",
        "type": type(error).__name__,
    }


def test_a_refused_job_leaves_no_partial_write(db: Session) -> None:
    """The result transaction is rolled back before the job is marked dead."""
    job_id = _queued(db)

    def half(session: Session, _job: Job, _now: datetime) -> None:
        session.add(Setting(key=_MARK, value=1))
        session.flush()
        raise ValueError("half")

    run_once(db, _NOW, half)
    db.commit()

    assert read_job(job_id).status == "dead"
    assert db.get(Setting, _MARK) is None


def test_a_worker_that_lost_its_claim_writes_nothing(db: Session) -> None:
    """Another worker took the job over, so the result of this one is rolled back."""
    job_id = _queued(db)
    token = uuid4()

    def overtaken(session: Session, _job: Job, _now: datetime) -> None:
        session.add(Setting(key=_MARK, value=1))
        session.flush()
        _steal(job_id, token)

    run_once(db, _NOW, overtaken)
    db.commit()

    assert db.scalar(select(Setting.key).where(Setting.key == _MARK)) is None
    taken = read_job(job_id)
    assert (taken.status, taken.claim_token) == ("running", token)


def test_a_change_queued_in_an_open_transaction_is_not_lost(db: Session) -> None:
    """A second request for a waiting job holds it until its own change is committed."""
    job_id = _queued(db)
    enqueue(db, "retrain_model", {"reason": "manual"}, _NOW)

    worker = Rival(lambda other: run_once(other, _NOW, _nothing))

    assert worker.join() is None
    db.commit()
    assert run_once(db, _NOW, _nothing) == job_id


def test_two_open_requests_queue_one_job(db: Session) -> None:
    """The second insert waits for the first and then joins it."""
    later = _NOW + timedelta(minutes=5)
    first = enqueue(db, "retrain_model", {"reason": "manual"}, later).id

    second = Rival(lambda other: enqueue(other, "retrain_model", {"reason": "manual"}, _NOW).id)
    assert second.blocked
    db.commit()

    assert second.join() == first
    assert db.scalars(select(Job.id)).all() == [first]
    assert read_job(first).run_after == _NOW


def _queued(db: Session) -> UUID:
    """Queue one manual retrain and commit it.

    Returns:
        The job id.
    """
    job_id = enqueue(db, "retrain_model", {"reason": "manual"}, _NOW).id
    db.commit()
    return job_id


def _steal(job_id: UUID, token: UUID) -> None:
    """Give the job another claim. A held row lock fails after two seconds."""
    engine = create_engine(database_url())
    with Session(engine) as other:
        other.execute(text("SET lock_timeout = '2s'"))
        other.execute(update(Job).where(Job.id == job_id).values(claim_token=token))
        other.commit()
    engine.dispose()


def _kill(_db: Session, _job: Job, _now: datetime) -> None:
    """Die in the middle of the job.

    Raises:
        _Killed: Always.
    """
    raise _Killed


def _nothing(_db: Session, _job: Job, _now: datetime) -> None:
    """A job with no work."""
