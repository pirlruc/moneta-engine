"""How the worker stops. This module loads nothing heavy, so it can be installed first."""

import os
import select
import signal
import weakref
from collections.abc import Iterator
from contextlib import contextmanager
from types import FrameType


class Interrupted(KeyboardInterrupt):
    """The grace period of a stop ran out while the worker was busy.

    It is a `KeyboardInterrupt`, so no handler of a job catches it, and the database driver
    cancels the running statement.
    """


class Stop:
    """Whether a stop was asked for.

    A request writes to a pipe that nothing reads, so it ends the current wait and every later
    one at once. A signal handler can make the request, because writing takes no lock.
    """

    def __init__(self) -> None:
        self.requested = False
        self._reader, self._writer = os.pipe()
        weakref.finalize(self, os.close, self._reader)
        weakref.finalize(self, os.close, self._writer)

    def request(self) -> None:
        """Ask for the stop."""
        if not self.requested:
            self.requested = True
            os.write(self._writer, b"stop")

    def wait(self, seconds: float) -> None:
        """Wait for this long, or until a stop is asked for."""
        select.select([self._reader], [], [], seconds)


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
            stop.request()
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
