"""Run the refresh jobs that a test queued, as the worker does. Synthetic rows only."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select

from moneta.jobs.worker import run_once
from moneta.models import Job
from pipeline_support import session

KIND = "reclassify_staging"


def refreshed() -> None:
    """Drop every other job, then run the waiting refreshes. Each one must succeed."""
    later = datetime.now(UTC) + timedelta(hours=1)
    with session() as db:
        db.execute(delete(Job).where(Job.kind != KIND))
        db.commit()
        while run_once(db, later) is not None:
            pass
        left = select(Job.status, Job.last_error_code, Job.payload).where(Job.status != "done")
        unfinished = db.execute(left).all()
        assert not unfinished, unfinished


def waiting() -> list[dict[str, object]]:
    """Read the payloads of the refreshes still waiting.

    Returns:
        The payloads.
    """
    with session() as db:
        stmt = select(Job.payload).where(Job.kind == KIND, Job.status == "queued")
        return list(db.scalars(stmt))
