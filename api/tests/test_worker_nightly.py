"""The nightly work runs once for each day, also when 03:00 was missed."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session

from auth_support import database_url
from moneta.jobs.schedule import schedule_nightly
from moneta.models import Job
from worker_support import wipe_jobs

_THREE = datetime(2024, 8, 2, 3, 0, tzinfo=UTC)


@pytest.fixture(name="db")
def fixture_db() -> Iterator[Session]:
    """A session on an empty queue with no night recorded."""
    wipe_jobs()
    engine = create_engine(database_url())
    with Session(engine) as db:
        yield db
    engine.dispose()
    wipe_jobs()


def test_a_missed_minute_runs_once(db: Session) -> None:
    """A worker that starts at 03:07 queues the night, and only once."""
    schedule_nightly(db, _THREE + timedelta(minutes=7))
    db.commit()
    first = _kinds(db)

    schedule_nightly(db, _THREE + timedelta(hours=9))

    assert first == ["lint_rules", "retrain_model", "suggest_rules"]
    assert _kinds(db) == first


def test_a_finished_night_is_not_queued_again_in_the_same_minute(db: Session) -> None:
    """The next poll after the worker ran the jobs adds nothing."""
    schedule_nightly(db, _THREE)
    db.execute(update(Job).values(status="done"))

    schedule_nightly(db, _THREE + timedelta(seconds=30))

    assert len(_kinds(db)) == 3


def test_the_next_night_waits_for_three(db: Session) -> None:
    """Nothing is due before 03:00, and a long outage runs once and not once for each day."""
    schedule_nightly(db, _THREE)
    db.execute(update(Job).values(status="done"))

    schedule_nightly(db, _THREE + timedelta(days=1, minutes=-1))
    before = len(_kinds(db))
    schedule_nightly(db, _THREE + timedelta(days=5, hours=12))

    assert before == 3
    assert len(_kinds(db)) == 6


def _kinds(db: Session) -> list[str]:
    """The kinds of every job, sorted."""
    return sorted(db.scalars(select(Job.kind)))
