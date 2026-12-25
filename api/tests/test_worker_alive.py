"""The claim is renewed, a lost database is survived, and health is reported."""

import logging
import os
import signal
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import Engine, create_engine, make_url
from sqlalchemy.orm import Session

from auth_support import database_url
from moneta.jobs import health
from moneta.jobs import loop as looping
from moneta.jobs.pulse import Pulse
from moneta.jobs.stop import Stop
from moneta.jobs.worker import Beat, run_once
from moneta.models import Job
from worker_support import NOW, idle_engine, queued_retrain, read_job

__all__ = ["idle_engine"]


def test_the_claim_is_renewed_while_the_job_runs(engine: Engine) -> None:
    """A second connection moves the end of the lease."""
    job_id = queued_retrain(engine, "manual")
    renewed = threading.Event()
    seen: list[datetime | None] = []

    def slow(_db: Session, _job: Job, _now: datetime) -> None:
        assert renewed.wait(10)
        seen.append(read_job(job_id).locked_until)

    with Session(engine) as db:
        run_once(db, NOW, slow, Beat(alive=renewed.set, every=0.01))

    assert seen[0] is not None and seen[0] > NOW + timedelta(days=1)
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
    count = len(calls)
    with Pulse(broken, 0.001, 0) as expired:
        assert expired.ended(10)
    assert count >= 2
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
        return NOW

    options = looping.Options(clock=clock, health=tmp_path / "alive", pause=0.01)
    looping.serve(engine, Stop(), options)
    engine.dispose()

    assert len(rounds) == 3
    assert "round_failed error=OperationalError" in caplog.text
    assert "warm_up_failed error=OperationalError" in caplog.text


def test_the_health_file_is_fresh_for_90_seconds(tmp_path: Path) -> None:
    """A missing or old file is not alive."""
    path = tmp_path / "alive"
    assert not health.alive(path)
    health.touch(path)
    assert health.alive(path)
    old = time.time() - 91
    os.utime(path, (old, old))
    assert not health.alive(path)
