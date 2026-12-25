"""Run one claimed job. Its result is written only while the claim is still ours."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from types import TracebackType
from uuid import UUID

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.diagnostics import run_lint
from moneta.jobs.lease import LEASE, extend, fail, finish, release
from moneta.jobs.lease import claim as claim_job
from moneta.jobs.memory import loaded
from moneta.jobs.merchants import recompute
from moneta.jobs.pulse import Pulse
from moneta.jobs.refresh import refresh_batch
from moneta.jobs.retrain import retrain
from moneta.jobs.stop import Interrupted
from moneta.jobs.suggest import run_suggest
from moneta.models import Job, ModelRun
from moneta.reading import uuid_of
from moneta.runs.perform import perform

_LOG = logging.getLogger(__name__)
_Act = Callable[[DbSession, Job, datetime], None]


def _quiet() -> None:
    """Nobody watches a single pass."""


@dataclass(frozen=True)
class Beat:
    """How a running job renews its claim.

    Attributes:
        alive: Called after each renewal.
        every: Seconds between renewals.
        limit: Seconds after which a job is taken to hang, and is renewed no more.
    """

    alive: Callable[[], None] = _quiet
    every: float = 30.0
    limit: float = 900.0


class _Trap:
    """Keep what a job raised, so that the failure can be recorded. A stop passes through."""

    def __init__(self) -> None:
        """Start with nothing caught."""
        self.error: Exception | None = None

    def __enter__(self) -> "_Trap":
        """Return the trap."""
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> bool:
        """Keep an ordinary exception.

        Returns:
            True when the exception was kept.
        """
        if isinstance(error, Exception):
            self.error = error
            return True
        return False


def run_once(
    db: DbSession,
    now: datetime,
    act: _Act | None = None,
    beat: Beat | None = None,
) -> UUID | None:
    """Claim one due job, run it, and record how it ended.

    Args:
        db: A session. It is committed: the claim, the result, and a failure are separate.
        now: The current time.
        act: The work. The default runs the job kind.
        beat: How the claim is renewed.

    Returns:
        The job id, or None when nothing was due.

    Raises:
        Interrupted: A stop ended the job. It is queued again.
    """
    job = claim_job(db, now)
    if job is None:
        return None
    try:
        error = _work(db, job, now, retrain_job if act is None else act, beat or Beat())
    except Interrupted:
        release(db, job)
        db.commit()
        _LOG.warning("job_released id=%s kind=%s", job.id, job.kind)
        raise
    if error is not None:
        code = fail(db, job, now, error)
        db.commit()
        _LOG.warning(
            "job_failed id=%s kind=%s code=%s error=%s",
            job.id,
            job.kind,
            code,
            type(error).__name__,
        )
    return job.id


def warm_up(db: DbSession, now: datetime) -> None:
    """Fit the active model when this process does not hold it. The session is committed."""
    stmt = select(ModelRun.version).where(ModelRun.active.is_(True))
    version = db.scalars(stmt).first()
    if version is not None and not loaded(version):
        retrain(db, now)
    db.commit()


def retrain_job(db: DbSession, job: Job, now: datetime) -> None:
    """Run one known job. Any other kind is refused.

    Raises:
        ValueError: The kind is not one this worker runs.
    """
    if job.kind == "retrain_model":
        retrain(db, now)
        return
    if job.kind == "reclassify_staging":
        _reclassify(db, job)
        return
    if job.kind == "apply_reclassify_run":
        perform(db, job, now)
        return
    if _diagnostic(db, job, now):
        return
    message = job.kind
    raise ValueError(message)


def _work(
    db: DbSession,
    job: Job,
    now: datetime,
    act: _Act,
    beat: Beat,
) -> Exception | None:
    """Do the job while its claim is renewed, then write the result or roll it back.

    Returns:
        What the job raised, or None.
    """
    engine = db.get_bind().engine
    with Pulse(lambda: _renew(engine, job, beat), beat.every, beat.limit), _Trap() as trap:
        try:
            act(db, job, now)
            if finish(db, job, now):
                db.commit()
            else:
                _LOG.warning("job_lost id=%s kind=%s", job.id, job.kind)
        finally:
            db.rollback()
    return trap.error


def _renew(engine: Engine, job: Job, beat: Beat) -> None:
    """Extend the claim on a connection of its own."""
    with DbSession(engine) as db:
        extend(db, job, datetime.now(UTC) + LEASE)
        db.commit()
    beat.alive()


def _diagnostic(db: DbSession, job: Job, now: datetime) -> bool:
    """Run a lint, suggestion, or merchant-key job.

    Returns:
        True when this worker handled the kind.
    """
    if job.kind == "lint_rules":
        run_lint(db, now)
        return True
    if job.kind == "suggest_rules":
        run_suggest(db, now)
        return True
    if job.kind == "recompute_merchant_keys":
        recompute(db)
        return True
    return False


def _reclassify(db: DbSession, job: Job) -> None:
    """Refresh one batch. A missing id is refused.

    Raises:
        ValueError: The payload has no batch.
    """
    batch_id = uuid_of(job.payload.get("batch_id"))
    if batch_id is None:
        message = job.kind
        raise ValueError(message)
    refresh_batch(db, batch_id)
