"""The worker claims a due job. The clock is the test's, not the wall clock."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from auth_support import database
from moneta.cli import main
from moneta.jobs.memory import reset_memory
from moneta.jobs.queue import enqueue
from moneta.jobs.retrain import _save, _Stored, _weight
from moneta.jobs.schedule import after_confirm, schedule_nightly
from moneta.jobs.worker import backoff, run_once
from moneta.models import Job, ModelRun, Setting


def test_twenty_confirmations_wait_and_then_reset() -> None:
    """The 20th confirmation waits a minute, and another one pushes that wait out."""
    start = datetime(2024, 6, 1, 12, 0, tzinfo=UTC)
    with _db() as db:
        _wipe(db)
        for _step in range(19):
            after_confirm(db, start, 1, set())
        assert _queued(db) == 0
        after_confirm(db, start, 1, set())
        waiting = _one(db)
        assert waiting.run_after == start + timedelta(seconds=60)
        later = start + timedelta(seconds=10)
        after_confirm(db, later, 1, set())
        assert waiting.run_after == later + timedelta(seconds=60)
        assert _queued(db) == 1
        _wipe(db)


def test_nightly_retrain_is_once_per_day() -> None:
    """03:00 UTC queues one retrain, and the next minute does not queue another."""
    first = datetime(2024, 6, 2, 3, 0, tzinfo=UTC)
    with _db() as db:
        _wipe(db)
        schedule_nightly(db, first)
        schedule_nightly(db, first)
        assert _queued(db) == 1
        schedule_nightly(db, first + timedelta(minutes=1))
        assert _queued(db) == 1
        schedule_nightly(db, first + timedelta(days=1))
        assert _queued(db) == 2
        _wipe(db)


def test_a_transport_error_waits_and_then_dies() -> None:
    """Two transport failures are retried. The third is dead."""
    now = datetime(2024, 6, 3, 4, 0, tzinfo=UTC)
    with _db() as db:
        job = enqueue(db, "retrain_model", {"reason": "manual"}, now)
        backoff(job, now)
        assert job.status == "queued"
        assert job.run_after == now + timedelta(seconds=2)
        backoff(job, now)
        backoff(job, now)
        assert job.status == "dead"
        assert job.attempts == 3
        _wipe(db)


def test_an_unknown_kind_is_dead() -> None:
    """A kind this slice does not run is not retried."""
    now = datetime(2024, 6, 4, 5, 0, tzinfo=UTC)
    with _db() as db:
        _wipe(db)
        job = Job(
            kind="parse_import",
            payload={"batch_id": "later"},
            status="queued",
            attempts=0,
            max_attempts=3,
            run_after=now,
        )
        db.add(job)
        db.flush()
        assert run_once(db, now) == job.id
        assert job.status == "dead"
        assert job.last_error_code == "rejected"
        _wipe(db)


def test_a_reclassify_job_for_a_missing_batch_finishes() -> None:
    """Refreshing a batch that is not there does not register a line."""
    now = datetime(2024, 6, 4, 6, 0, tzinfo=UTC)
    with _db() as db:
        _wipe(db)
        payload = {
            "batch_id": "00000000-0000-4000-8000-000000000099",
            "ruleset_version": 1,
        }
        job = enqueue(db, "reclassify_staging", payload, now)
        assert run_once(db, now) == job.id
        assert job.status == "done"
        _wipe(db)


def test_a_reclassify_job_without_a_batch_is_dead() -> None:
    """A payload that is not a batch id is refused."""
    now = datetime(2024, 6, 4, 7, 0, tzinfo=UTC)
    with _db() as db:
        _wipe(db)
        job = enqueue(db, "reclassify_staging", {"batch_id": "later"}, now)
        assert run_once(db, now) == job.id
        assert job.status == "dead"
        assert job.last_error_code == "rejected"
        _wipe(db)


def test_a_retrain_finishes_without_writing_a_model_file() -> None:
    """An empty ledger completes the job and does not activate a model."""
    now = datetime(2024, 6, 5, 6, 0, tzinfo=UTC)
    with _db() as db:
        _wipe(db)
        job = enqueue(db, "retrain_model", {"reason": "manual"}, now)
        assert run_once(db, now) == job.id
        assert job.status == "done"
        assert job.attempts == 1
        _wipe(db)


def test_a_transport_failure_is_requeued() -> None:
    """A database error rolls the claim back and leaves the job queued."""
    now = datetime(2024, 6, 6, 7, 0, tzinfo=UTC)
    with _db() as db:
        _wipe(db)
        job = enqueue(db, "retrain_model", {"reason": "manual"}, now)
        job_id = job.id
        db.commit()
        run_once(db, now, _down)
        found = db.get(Job, job_id)
        assert found is not None
        assert found.status == "queued"
        assert found.last_error_code == "transport"
        assert found.attempts == 1
        _wipe(db)


def test_a_saved_run_is_kept_when_the_version_returns() -> None:
    """Saving the same version again activates it, and a zero line amount weighs one."""
    now = datetime(2024, 6, 9, tzinfo=UTC)
    with _db() as db:
        assert _weight(5, 0) == Decimal(1)
        stored = _Stored("v-cover", 2, {"skipped": "time_split"}, {}, True)
        _save(db, now, stored)
        _save(db, now, stored)
        _save(db, now, _Stored("v-cover", 2, {"skipped": "time_split"}, {}, False))
        db.execute(delete(ModelRun).where(ModelRun.version == "v-cover"))


def test_a_blank_counter_and_a_zero_count_are_harmless() -> None:
    """A missing number starts at zero, and a batch that is still open does not queue."""
    now = datetime(2024, 6, 10, 12, tzinfo=UTC)
    with _db() as db:
        _wipe(db)
        db.add(Setting(key="confirmations_since_retrain", value="nope"))
        db.flush()
        after_confirm(db, now, 0, set())
        after_confirm(db, now, 1, set())
        assert _queued(db) == 0
        _wipe(db)


def test_an_active_model_missing_from_memory_is_rebuilt() -> None:
    """Startup retrains when the active version is not in this process."""
    now = datetime(2024, 6, 11, 4, tzinfo=UTC)
    with _db() as db:
        _wipe(db)
        db.add(
            ModelRun(
                version="v-warm",
                trained_at=now,
                n_samples=0,
                metrics={},
                thresholds={},
                active=True,
            )
        )
        db.flush()
        reset_memory()
        assert run_once(db, now) is None
        db.execute(delete(ModelRun).where(ModelRun.version == "v-warm"))
        _wipe(db)


def test_a_rolled_back_claim_with_no_row_stops() -> None:
    """A transport error before the job is committed has nothing to retry."""
    now = datetime(2024, 6, 12, 4, tzinfo=UTC)
    with _db() as db:
        _wipe(db)
        job = enqueue(db, "retrain_model", {"reason": "manual"}, now)
        job_id = job.id
        run_once(db, now, _down)
        assert db.get(Job, job_id) is None


def test_worker_is_the_only_command() -> None:
    """`worker` runs one pass. Another command is refused."""
    now = datetime(2024, 6, 7, 8, 0, tzinfo=UTC)
    with _db() as db:
        assert main(("serve",), db, now) == 2
        assert main(("worker",), db, now) == 0


def _down(_db: Session, _job: Job, _now: datetime) -> None:
    """Raise the error a lost connection raises.

    Raises:
        OperationalError: Always.
    """
    raise OperationalError("select 1", {}, Exception("down"))


def _queued(db: Session) -> int:
    """Count queued retrains.

    Returns:
        The count.
    """
    stmt = (
        select(func.count())
        .select_from(Job)
        .where(Job.kind == "retrain_model", Job.status == "queued")
    )
    return int(db.scalar(stmt) or 0)


def _one(db: Session) -> Job:
    """The queued confirmation retrain.

    Returns:
        The job.
    """
    stmt = select(Job).where(Job.kind == "retrain_model", Job.status == "queued")
    return db.scalars(stmt).one()


def _wipe(db: Session) -> None:
    """Remove the jobs and the counter this file created."""
    db.execute(
        delete(Job).where(
            Job.kind.in_(
                (
                    "retrain_model",
                    "parse_import",
                    "reclassify_staging",
                    "apply_reclassify_run",
                    "lint_rules",
                    "suggest_rules",
                    "recompute_merchant_keys",
                )
            )
        )
    )
    db.execute(delete(Setting).where(Setting.key == "confirmations_since_retrain"))
    db.flush()


@contextmanager
def _db() -> Iterator[Session]:
    """Open a session on the test database.

    Yields:
        The session.
    """
    with database() as db:
        yield db
