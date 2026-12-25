"""A thread that repeats one call while the main thread is busy."""

import logging
import threading
import time
from collections.abc import Callable
from types import TracebackType

from sqlalchemy.exc import SQLAlchemyError

_LOG = logging.getLogger(__name__)


class Pulse:
    """Call `beat` every `every` seconds inside a `with` block, for at most `limit` seconds.

    The limit means that a job which hangs stops renewing its claim.
    """

    def __init__(self, beat: Callable[[], None], every: float, limit: float) -> None:
        self._beat = beat
        self._every = every
        self._limit = limit
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self) -> "Pulse":
        """Start the thread.

        Returns:
            This pulse.
        """
        self._thread.start()
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        """Stop the thread and wait for its last call."""
        self._done.set()
        self._thread.join()

    def ended(self, wait: float) -> bool:
        """Return whether the thread ends within `wait` seconds."""
        self._thread.join(wait)
        return not self._thread.is_alive()

    def _run(self) -> None:
        """Beat until the block ends or the limit passes. A lost beat is logged."""
        end = time.monotonic() + self._limit
        while not self._done.wait(self._every) and time.monotonic() < end:
            try:
                self._beat()
            except (SQLAlchemyError, OSError) as exc:
                _LOG.warning("beat_failed error=%s", type(exc).__name__)
