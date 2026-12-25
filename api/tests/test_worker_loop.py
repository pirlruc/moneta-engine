"""The loop stops on a signal, renews its claim, survives a lost database, and reports health."""

import logging
import os
import signal
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import Engine, create_engine, make_url, select
from sqlalchemy.orm import Session

from auth_support import database_url
from moneta.jobs import health
from moneta.jobs import loop as looping
from moneta.jobs.pulse import Pulse
from moneta.jobs.queue import enqueue
from moneta.jobs.stop import Interrupted, Stop, listening
from moneta.jobs.worker import Beat, run_once
from moneta.models import Job, Setting
from worker_support import read_job, wipe_jobs

# After 03:00, with the night already recorded, so the loop queues nothing of its own.
_NOW = datetime(2024, 7, 1, 12, tzinfo=UTC)
_MARK = "worker-test-marker"


@pytest.fixture(name="engine")
def fixture_engine() -> Iterator[Engine]:
    """An empty queue whose night has run."""
    wipe_jobs()
    engine = create_engine(database_url())
    with Session(engine) as db:
        db.add(Setting(key="worker.nightly_last", value=_NOW.date().isoformat()))
        db.commit()
    yield engine
    engine.dispose()
    wipe_jobs()


def test_a_stop_lets_the_current_job_finish_and_claims_no_other(
    engine: Engine, tmp_path: Path
) -> None:
    """SIGTERM during a job ends the loop after that job."""
    first = _queued(engine, "manual")
    second = _queued(engine, "batch_done", _NOW + timedelta(microseconds=1))
    before = signal.getsignal(signal.SIGTERM)

    def stop_now(_db: Session, _job: Job, _now: datetime) -> None:
        signal.raise_signal(signal.SIGTERM)

    looping.serve(engine, Stop(), _options(tmp_path, stop_now, datetime(2024, 7, 2, tzinfo=UTC)))

    assert read_job(first).status == "done"
    assert read_job(second).status == "queued"
    assert signal.getsignal(signal.SIGTERM) is before
    assert signal.getitimer(signal.ITIMER_REAL) == (0.0, 0.0)
    assert health.alive(tmp_path / "alive")


def test_a_job_that_outlives_the_grace_period_goes_back(engine: Engine, tmp_path: Path) -> None:
    """Its writes are rolled back, it is queued again, and the attempt does not count."""
    job_id = _queued(engine, "manual")

    def endless(db: Session, _job: Job, _now: datetime) -> None:
        db.add(Setting(key=_MARK, value=1))
        db.flush()
        signal.raise_signal(signal.SIGTERM)
        threading.Event().wait()

    looping.serve(engine, Stop(), _options(tmp_path, endless, grace=0.05))

    job = read_job(job_id)
    assert (job.status, job.attempts, job.locked_until) == ("queued", 0, None)
    with Session(engine) as db:
        assert db.get(Setting, _MARK) is None


def test_the_claim_is_renewed_while_the_job_runs(engine: Engine) -> None:
    """A second connection moves the end of the lease."""
    job_id = _queued(engine, "manual")
    renewed = threading.Event()
    seen: list[datetime | None] = []

    def slow(_db: Session, _job: Job, _now: datetime) -> None:
        assert renewed.wait(10)
        seen.append(read_job(job_id).locked_until)

    with Session(engine) as db:
        run_once(db, _NOW, slow, Beat(alive=renewed.set, every=0.01))

    assert seen[0] is not None and seen[0] > _NOW + timedelta(days=1)
    assert read_job(job_id).status == "done"


def test_a_hung_job_stops_renewing() -> None:
    """After the limit no more beats are made, and a failed beat does not end the thread."""
    calls: list[int] = []
    failed = threading.Event()

    def broken() -> None:
        calls.append(1)
        if len(calls) > 1:
            failed.set()
        raise OSError("no file")

    with Pulse(broken, 0.001, 30):
        assert failed.wait(10)
    with Pulse(broken, 0.001, 0):
        time.sleep(0.02)
    assert len(calls) >= 2
    count = len(calls)
    with Pulse(broken, 0.001, 0):
        time.sleep(0.02)
    assert len(calls) == count


def test_a_lost_database_does_not_end_the_loop(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each round fails, is logged by its class name, and the health file grows old."""
    # The migration fixture reads alembic.ini, and its log setup turns other loggers off.
    monkeypatch.setattr(logging.getLogger("moneta.jobs.loop"), "disabled", False)
    away = make_url(database_url()).set(port=1)
    engine = create_engine(away)
    rounds: list[int] = []

    def clock() -> datetime:
        rounds.append(1)
        if len(rounds) > 2:
            signal.raise_signal(signal.SIGTERM)
        return _NOW

    options = looping.Options(clock=clock, health=tmp_path / "alive", pause=0.01)
    looping.serve(engine, Stop(), options)
    engine.dispose()

    assert len(rounds) == 3
    assert "round_failed error=OperationalError" in caplog.text
    assert "warm_up_failed error=OperationalError" in caplog.text


def test_a_stop_during_the_warm_up_ends_the_worker(
    engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fit that outlives the grace period is interrupted before any claim."""
    job_id = _queued(engine, "manual")

    def stuck(_db: Session, _now: datetime) -> None:
        raise Interrupted

    monkeypatch.setattr(looping, "warm_up", stuck)
    looping.serve(engine, Stop(), _options(tmp_path, None))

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


def test_the_health_file_is_fresh_for_90_seconds(tmp_path: Path) -> None:
    """A missing or old file is not alive."""
    path = tmp_path / "alive"
    assert not health.alive(path)
    health.touch(path)
    assert health.alive(path)
    old = time.time() - 91
    os.utime(path, (old, old))
    assert not health.alive(path)


def test_an_idle_loop_waits_and_stops(engine: Engine, tmp_path: Path) -> None:
    """With nothing due the loop sleeps, and a stop ends the sleep."""
    timer = threading.Timer(0.2, signal.pthread_kill, (threading.get_ident(), signal.SIGTERM))
    options = looping.Options(clock=lambda: _NOW, health=tmp_path / "alive", pause=30)
    started = time.monotonic()
    timer.start()

    looping.serve(engine, Stop(), options)

    assert time.monotonic() - started < 10
    with Session(engine) as db:
        assert db.scalars(select(Job.id)).all() == []


def _options(
    folder: Path,
    act: looping.Act | None,
    now: datetime = _NOW,
    grace: float = 20.0,
) -> looping.Options:
    """Options for one test loop."""
    return looping.Options(
        act=act, clock=lambda: now, health=folder / "alive", pause=0.01, grace=grace
    )


def _queued(engine: Engine, reason: str, when: datetime = _NOW) -> UUID:
    """Queue one retrain.

    Returns:
        The job id.
    """
    with Session(engine) as db:
        job_id = enqueue(db, "retrain_model", {"reason": reason}, when).id
        db.commit()
    return job_id
