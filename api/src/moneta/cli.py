"""Command line entry point. `worker` runs one pass and returns."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy.orm import Session as DbSession

from moneta.jobs.worker import run_once
from moneta.migration.command import migrate


def main(argv: Sequence[str], db: DbSession, now: datetime) -> int:
    """Run one worker pass, or prepare a legacy label map.

    Returns:
        Zero after a pass, 2 for an unknown command, 3 when legacy apply was
        asked for, or 4 when a legacy name is not in the taxonomy.
    """
    if tuple(argv) == ("worker",):
        run_once(db, now)
        db.commit()
        return 0
    if argv and argv[0] == "migrate-legacy":
        return migrate(tuple(argv[1:]), db)
    return 2
