"""The worker process: poll, do the night, run one job, say it is alive, and stop on request."""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.health import PATH, touch
from moneta.jobs.nightly import run_nightly
from moneta.jobs.pulse import Pulse
from moneta.jobs.stop import Interrupted, Stop, listening
from moneta.jobs.worker import Beat, run_once, warm_up
from moneta.models import Job

_LOG = logging.getLogger(__name__)
Act = Callable[[DbSession, Job, datetime], None]


def _utc() -> datetime:
    """Return the current UTC time."""
    return datetime.now(UTC)


@dataclass(frozen=True)
class Options:
    """What a test may change about the loop.

    Attributes:
        act: The work of a job. The default runs its kind.
        clock: The current time.
        health: The file that is touched.
        pause: Seconds to wait when nothing is due.
        grace: Seconds the current job may take after a stop is asked for.
    """

    act: Act | None = None
    clock: Callable[[], datetime] = field(default=_utc)
    health: Path = PATH
    pause: float = 2.0
    grace: float = 20.0


def serve(engine: Engine, stop: Stop, options: Options | None = None) -> None:
    """Run jobs until a stop is asked for.

    Args:
        engine: The database.
        stop: Set by SIGTERM and SIGINT.
        options: The defaults of a real worker.
    """
    chosen = options or Options()
    with listening(stop, chosen.grace):
        try:
            _run(engine, stop, chosen)
        except Interrupted:
            _LOG.warning("stopped_during_work")


def _run(engine: Engine, stop: Stop, options: Options) -> None:
    """Fit the active model once, then poll."""
    _alive(options)
    if stop.requested:
        return
    _warm(engine, options)
    while not stop.requested:
        if _round(engine, options) is None:
            stop.wait(options.pause)


def _alive(options: Options) -> None:
    """Touch the health file."""
    touch(options.health)


def _warm(engine: Engine, options: Options) -> None:
    """Fit the active model before the first refresh. Without it the worker still runs."""
    with Pulse(lambda: _alive(options), 30.0, 900.0):
        try:
            with DbSession(engine) as db:
                warm_up(db, options.clock())
        except (SQLAlchemyError, ValueError, MemoryError) as exc:
            _LOG.warning("warm_up_failed error=%s", type(exc).__name__)


def _round(engine: Engine, options: Options) -> UUID | None:
    """Do the night when it is due, and run one job. A lost database is not fatal.

    Returns:
        The job that ran, or None.
    """
    beat = Beat(alive=lambda: _alive(options))
    try:
        with DbSession(engine) as db:
            now = options.clock()
            run_nightly(db, now)
            db.commit()
            ran = run_once(db, now, options.act, beat)
    except SQLAlchemyError as exc:
        _LOG.warning("round_failed error=%s", type(exc).__name__)
        return None
    _alive(options)
    return ran
