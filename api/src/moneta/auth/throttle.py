"""Login rate limit per IP and exponential lockout per user."""

from collections import defaultdict
from collections.abc import Callable
from datetime import datetime, timedelta

_WINDOW = timedelta(seconds=60)
_LIMIT = 5
_LOCK_AFTER = 5
_CAP_MINUTES = 60


class LoginThrottle:
    """In-process counters. A restart clears them."""

    def __init__(self, now: Callable[[], datetime]) -> None:
        self._now = now
        self._hits: dict[str, list[datetime]] = defaultdict(list)
        self._failures: dict[str, int] = {}
        self._locked_until: dict[str, datetime] = {}

    def ip_blocked(self, ip: str) -> bool:
        """Return whether this address is over five attempts in a minute."""
        now = self._now()
        recent = [stamp for stamp in self._hits[ip] if now - stamp < _WINDOW]
        self._hits[ip] = recent
        if len(recent) >= _LIMIT:
            return True
        recent.append(now)
        return False

    def locked_until(self, username: str) -> datetime | None:
        """Return the lock expiry, or None when the user may try."""
        until = self._locked_until.get(username.casefold())
        if until is None or until <= self._now():
            return None
        return until

    def record_failure(self, username: str) -> datetime | None:
        """Count a bad password and lock after five failures.

        Returns:
            The new lock expiry, or None when the user is not locked yet.
        """
        key = username.casefold()
        count = self._failures.get(key, 0) + 1
        self._failures[key] = count
        if count < _LOCK_AFTER:
            return None
        minutes = min(_CAP_MINUTES, 2 ** (count - _LOCK_AFTER))
        until = self._now() + timedelta(minutes=minutes)
        self._locked_until[key] = until
        return until

    def clear(self, username: str) -> None:
        """Forget failures after a successful sign-in."""
        key = username.casefold()
        self._failures.pop(key, None)
        self._locked_until.pop(key, None)
