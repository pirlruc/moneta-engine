"""Drop old reclassify previews. The audit log keeps the summary."""

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.models import ReclassifyRun

_KEEP = timedelta(days=180)


def prune_runs(db: DbSession, now: datetime) -> int:
    """Delete previews older than 180 days.

    Returns:
        How many previews were deleted.
    """
    cutoff = now - _KEEP
    stmt = select(ReclassifyRun).where(ReclassifyRun.created_at < cutoff)
    rows = list(db.scalars(stmt))
    for row in rows:
        db.delete(row)
    return len(rows)
