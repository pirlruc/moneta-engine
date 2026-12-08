"""Flush a rule change and report a constraint failure."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession


def rejected(db: DbSession) -> bool:
    """Return whether the database rejected the pending rows."""
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return True
    return False
