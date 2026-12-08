"""Command line entry point. `worker` runs one pass and returns."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy.orm import Session as DbSession

from moneta.jobs.worker import run_once


def main(argv: Sequence[str], db: DbSession, now: datetime) -> int:
    """Run one worker pass when the command is `worker`.

    Returns:
        Zero after a pass, or 2 when the command is not `worker`.
    """
    if tuple(argv) != ("worker",):
        return 2
    run_once(db, now)
    db.commit()
    return 0
