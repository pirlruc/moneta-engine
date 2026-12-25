"""Delete sign-in sessions that have ended."""

from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSession

from moneta.models.identity import Session as SessionRow

_KEEP = timedelta(days=1)
_CHUNK = 1000


def purge_sessions(db: DbSession, now: datetime) -> int:
    """Delete the sessions that expired more than a day ago, 1,000 at a time.

    Args:
        db: The session. The caller commits.
        now: The current time.

    Returns:
        How many were deleted.
    """
    ended = select(SessionRow.token_hash).where(SessionRow.expires_at < now - _KEEP).limit(_CHUNK)
    stmt = delete(SessionRow).where(SessionRow.token_hash.in_(ended)).returning(SessionRow.user_id)
    total = 0
    while True:
        gone = len(db.scalars(stmt.execution_options(synchronize_session=False)).all())
        total += gone
        if gone < _CHUNK:
            return total
