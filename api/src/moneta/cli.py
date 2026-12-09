"""Command line entry point. `worker` runs one pass and returns."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy.orm import Session as DbSession

from moneta.jobs.worker import run_once
from moneta.migration.command import migrate
from moneta.reports.command import parity


def main(argv: Sequence[str], db: DbSession, now: datetime) -> int:
    """Run one worker pass, prepare a legacy label map, or print a parity report.

    Returns:
        Zero after a pass, a legacy run, or a parity report. 2 for an unknown
        command or a bad report file. 4 when a legacy name or the confirming
        user is missing.
    """
    if tuple(argv) == ("worker",):
        run_once(db, now)
        db.commit()
        return 0
    if argv and argv[0] == "migrate-legacy":
        return migrate(tuple(argv[1:]), db, now)
    if argv and argv[0] == "parity-report":
        return parity(tuple(argv[1:]))
    return 2
