"""`worker --check`. It reads one file, so it needs no database, no secret, and no model."""

from moneta.commands import OK, UNEXPECTED, USAGE, Refused
from moneta.jobs import health


def run(args: tuple[str, ...]) -> int:
    """Report whether the worker loop touched its file in the last 90 seconds.

    Returns:
        Zero when it did, and 1 when the file is older or missing.

    Raises:
        Refused: There is an argument after `--check`.
    """
    if args:
        raise Refused(USAGE, "worker --check takes no argument")
    if health.alive(health.PATH):
        return OK
    print("worker_not_alive")
    return UNEXPECTED
