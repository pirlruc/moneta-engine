"""The legacy commands on a session that is already open."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy.orm import Session as DbSession

from moneta.migration.command import migrate
from moneta.reports.command import parity


def main(argv: Sequence[str], db: DbSession, now: datetime) -> int:
    """Prepare a legacy label map, or print a parity report.

    Returns:
        Zero after a legacy run or a parity report. 2 for an unknown command or a
        bad report file. 4 when a legacy name or the confirming user is missing.
    """
    if argv and argv[0] == "migrate-legacy":
        return migrate(tuple(argv[1:]), db, now)
    if argv and argv[0] == "parity-report":
        return parity(tuple(argv[1:]))
    return 2
