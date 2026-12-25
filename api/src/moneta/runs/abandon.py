"""Close the preview of an apply job that will not run again."""

from sqlalchemy import exists, update
from sqlalchemy.orm import Session as DbSession

from moneta.models import Job, ReclassifyRun
from moneta.reading import uuid_of

_KIND = "apply_reclassify_run"


def abandon(db: DbSession, job: Job) -> None:
    """Set the preview of a dead apply job to `failed`, so that it can be accepted again.

    A preview that another job has yet to write stays `applying`. Lines that were already
    written stay marked as applied, so a second acceptance leaves them alone.

    Args:
        db: The transaction that marks the job dead. The caller commits.
        job: The dead job. Any other kind changes nothing.
    """
    if job.kind != _KIND:
        return
    run_id = uuid_of(job.payload.get("run_id"))
    if run_id is None:
        return
    pending = exists().where(
        Job.id != job.id,
        Job.kind == _KIND,
        Job.status.in_(("queued", "running")),
        Job.payload.contains({"run_id": str(run_id)}),
    )
    stmt = update(ReclassifyRun).where(
        ReclassifyRun.id == run_id, ReclassifyRun.status == "applying", ~pending
    )
    db.execute(stmt.values(status="failed"))
