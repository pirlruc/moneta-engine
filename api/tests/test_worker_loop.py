"""The loop stops on a signal, renews its claim, survives a lost database, and reports health."""

import signal
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from moneta.jobs import health
from moneta.jobs import loop as looping
from moneta.jobs.stop import Interrupted, Stop, listening
from moneta.models import Job, Setting
from worker_support import NOW, idle_engine, loop_options, queued_retrain, read_job

__all__ = ["idle_engine"]
_MARK = "worker-test-marker"


def test_a_stop_lets_the_current_job_finish_and_claims_no_other(
    engine: Engine, tmp_path: Path
) -> None:
    """SIGTERM during a job ends the loop after that job."""
    first = queued_retrain(engine, "manual")
    second = queued_retrain(engine, "batch_done", NOW + timedelta(microseconds=1))
    before = signal.getsignal(signal.SIGTERM)

    def stop_now(_db: Session, _job: Job, _now: datetime) -> None:
        signal.raise_signal(signal.SIGTERM)

    looping.serve(
        engine, Stop(), loop_options(tmp_path, stop_now, datetime(2024, 7, 2, tzinfo=UTC))
    )

    assert read_job(first).status == "done"
    assert read_job(second).status == "queued"
    assert signal.getsignal(signal.SIGTERM) is before
    assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)
    assert health.alive(tmp_path / "alive")


def test_a_job_that_outlives_the_grace_period_goes_back(engine: Engine, tmp_path: Path) -> None:
    """Its writes are rolled back, it is queued again, and the attempt does not count."""
    job_id = queued_retrain(engine, "manual")

    def endless(db: Session, _job: Job, _now: datetime) -> None:
        db.add(Setting(key=_MARK, value=1))
        db.flush()
        signal.raise_signal(signal.SIGTERM)
        threading.Event().wait()

    looping.serve(engine, Stop(), loop_options(tmp_path, endless, grace=0.05))

    job = read_job(job_id)
    assert (job.status, job.attempts, job.locked_until) == ("queued", 0, None)
    with Session(engine) as db:
        assert db.get(Setting, _MARK) is None


def test_a_stop_during_the_warm_up_ends_the_worker(
    engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fit that outlives the grace period is interrupted before any claim."""
    job_id = queued_retrain(engine, "manual")

    def stuck(_db: Session, _now: datetime) -> None:
        raise Interrupted

    monkeypatch.setattr(looping, "warm_up", stuck)
    looping.serve(engine, Stop(), loop_options(tmp_path, None))

    assert read_job(job_id).status == "queued"


def test_a_second_signal_does_not_extend_the_grace_period() -> None:
    """The timer starts once."""
    stop = Stop()
    with listening(stop, 60):
        signal.raise_signal(signal.SIGINT)
        first = signal.getitimer(signal.ITIMER_REAL)[0]
        signal.raise_signal(signal.SIGTERM)
        assert signal.getitimer(signal.ITIMER_REAL)[0] <= first
        stop.wait(5)
    assert stop.requested


def test_an_idle_loop_waits_and_stops(engine: Engine, tmp_path: Path) -> None:
    """With nothing due the loop sleeps, and a stop ends the sleep."""
    timer = threading.Timer(0.2, signal.pthread_kill, (threading.get_ident(), signal.SIGTERM))
    options = looping.Options(clock=lambda: NOW, health=tmp_path / "alive", pause=30)
    started = time.monotonic()
    timer.start()

    looping.serve(engine, Stop(), options)

    assert time.monotonic() - started < 10
    with Session(engine) as db:
        assert db.scalars(select(Job.id)).all() == []


def test_a_stop_that_came_before_the_loop_fits_and_claims_nothing(
    engine: Engine, tmp_path: Path
) -> None:
    """A signal during the start of the process ends it at once."""
    job_id = queued_retrain(engine, "manual")
    stop = Stop()
    stop.request()
    stop.request()

    looping.serve(engine, stop, loop_options(tmp_path, None))

    assert read_job(job_id).status == "queued"
