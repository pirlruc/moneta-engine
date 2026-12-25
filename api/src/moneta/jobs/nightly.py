"""What the worker does once a day: queue the night, and delete what has aged out."""

from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, and_, delete, distinct, func, or_, select, update
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.schedule import schedule_nightly
from moneta.jobs.sessions import purge_sessions
from moneta.models import Allocation, Job, RuleStat, Txn
from moneta.runs.prune import prune_runs

_DONE = timedelta(days=30)
_DEAD = timedelta(days=180)
_RECENT = timedelta(days=30)


def run_nightly(db: DbSession, now: datetime) -> bool:
    """Do the nightly work when it is due.

    Args:
        db: The session. The caller commits, so the night is recorded with its work.
        now: The current time, in UTC.

    Returns:
        Whether the night ran.
    """
    if not schedule_nightly(db, now):
        return False
    purge_sessions(db, now)
    prune_runs(db, now)
    purge_jobs(db, now)
    count_recent_hits(db, now)
    return True


def purge_jobs(db: DbSession, now: datetime) -> int:
    """Delete finished jobs after 30 days, and dead ones after 180.

    Args:
        db: The session.
        now: The current time.

    Returns:
        How many jobs were deleted.
    """
    done = and_(Job.status == "done", _ended_before(now - _DONE))
    dead = and_(Job.status == "dead", _ended_before(now - _DEAD))
    stmt = delete(Job).where(or_(done, dead)).returning(Job.id)
    return len(db.scalars(stmt.execution_options(synchronize_session=False)).all())


def _ended_before(cutoff: datetime) -> ColumnElement[bool]:
    """Whether a job ended before this time.

    A job that 0.1.0 finished has no finish time, so its creation stands in.

    Returns:
        The condition.
    """
    unstamped = and_(Job.finished_at.is_(None), Job.created_at < cutoff)
    return or_(Job.finished_at < cutoff, unstamped)


def count_recent_hits(db: DbSession, now: datetime) -> None:
    """Store how many lines of the last 30 days each rule labelled.

    Args:
        db: The session.
        now: The current time.
    """
    recent = (
        select(func.count(distinct(Allocation.txn_id)))
        .join(Txn, Txn.id == Allocation.txn_id)
        .where(Allocation.rule_id == RuleStat.rule_id, Txn.confirmed_at >= now - _RECENT)
        .scalar_subquery()
    )
    stmt = update(RuleStat).values(hits_30d=recent).returning(RuleStat.rule_id)
    db.scalars(stmt.execution_options(synchronize_session=False)).all()
