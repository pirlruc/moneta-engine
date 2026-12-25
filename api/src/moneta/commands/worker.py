"""`worker` runs jobs until it is asked to stop."""

import logging

from moneta.commands import OK, USAGE, Refused
from moneta.commands.database import at_head, database_settings
from moneta.jobs.loop import serve
from moneta.jobs.stop import Interrupted, Stop, listening

_GRACE = 20.0
_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"


def run(args: tuple[str, ...]) -> int:
    """Run jobs until SIGTERM or SIGINT.

    Returns:
        Zero after a clean stop.

    Raises:
        Refused: An argument was given, or migrations are pending.
    """
    if args:
        raise Refused(USAGE, "worker takes only --check")
    logging.basicConfig(level=logging.WARNING, format=_FORMAT)
    logging.getLogger("moneta").setLevel(logging.INFO)
    url = database_settings().database_url
    stop = Stop()
    try:
        with listening(stop, _GRACE), at_head(url) as engine:
            serve(engine, stop)
    except Interrupted:
        return OK
    return OK
