"""How the worker stops. This module loads nothing heavy, so it can be installed first."""

import signal
import time
from collections.abc import Iterator
from contextlib import contextmanager
from types import FrameType

_STEP = 0.1


class Interrupted(KeyboardInterrupt):
    """The grace period of a stop ran out while the worker was busy.

    It is a `KeyboardInterrupt`, so no handler of a job catches it, and the database driver
    cancels the running statement.
    """


class Stop:
    """Whether a stop was asked for."""

    def __init__(self) -> None:
        """Start without a request."""
        self.requested = False

    def wait(self, seconds: float) -> None:
        """Sleep for this long, or until a stop is asked for."""
        end = time.monotonic() + seconds
        while not self.requested and time.monotonic() < end:
            time.sleep(_STEP)


@contextmanager
def listening(stop: Stop, grace: float) -> Iterator[None]:
    """Turn SIGTERM and SIGINT into a stop request, with a limit on the current work.

    Only the main thread can do this. After `grace` seconds the work is interrupted.

    Args:
        stop: The request to set.
        grace: The seconds the current work may still take.

    Yields:
        Nothing. The earlier handlers come back at the end.
    """

    def ask(_number: int, _frame: FrameType | None) -> None:
        """Record the request and start the grace period once."""
        if not stop.requested:
            stop.requested = True
            signal.setitimer(signal.ITIMER_REAL, grace)

    before = {number: signal.signal(number, ask) for number in (signal.SIGTERM, signal.SIGINT)}
    before[signal.SIGALRM] = signal.signal(signal.SIGALRM, _expire)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        for number, handler in before.items():
            signal.signal(number, handler)


def _expire(_number: int, _frame: FrameType | None) -> None:
    """Interrupt the work that outlived the grace period.

    Raises:
        Interrupted: Always.
    """
    raise Interrupted
