"""Command line entry point. `worker` runs one pass and returns."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy.orm import Session as DbSession

from moneta.jobs.worker import run_once
from moneta.migration.command import migrate


def main(argv: Sequence[str], db: DbSession, now: datetime) -> int:
    """Run one worker pass, or prepare a legacy label map.

    Returns:
        Zero after a pass or a legacy run, 2 for an unknown command, or 4
        when a legacy name or the confirming user is missing.
    """
    if tuple(argv) == ("worker",):
        run_once(db, now)
        db.commit()
        return 0
    if argv and argv[0] == "migrate-legacy":
        return migrate(tuple(argv[1:]), db, now)
    return 2
