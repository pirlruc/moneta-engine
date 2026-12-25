"""The sign-in limiter: five attempts a minute for an address, and a growing lock for a pair.

A pair is one name from one address, so a stranger cannot lock the owner out from elsewhere.
An attempt is counted as a failure before the password is checked, so attempts that run at
the same time cannot all pass the limit. The counters live in this process and are bounded.
"""

import math
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from moneta.logging import log

_WINDOW = timedelta(seconds=60)
_LIMIT = 5
_LOCK_AFTER = 5
_CAP_MINUTES = 60
_DOUBLINGS = 6
_FORGET = timedelta(hours=24)
_ENTRIES = 4096
_REPORT_AT = 100
_REPORT_WITHIN = timedelta(hours=1)

_Key = tuple[str, str]


@dataclass(frozen=True, slots=True)
class Refusal:
    """Why an attempt is refused, and for how many seconds."""

    code: Literal["locked", "rate_limited"]
    retry_after: int


@dataclass(slots=True)
class _Pair:
    """The failures of one name from one address."""

    last: datetime
    count: int = 0
    locked_until: datetime | None = None

    def locked(self, now: datetime) -> Refusal | None:
        """Return the lock that is active at `now`, or None."""
        if self.locked_until is None or self.locked_until <= now:
            return None
        return Refusal("locked", _seconds(self.locked_until - now))


class LoginThrottle:
    """In-process counters. A restart clears them."""

    def __init__(self, now: Callable[[], datetime], *, max_entries: int = _ENTRIES) -> None:
        """Start empty. `max_entries` bounds the address table and the pair table, each."""
        self._now = now
        self._max = max_entries
        self._guard = threading.Lock()
        self._hits: dict[str, deque[datetime]] = {}
        self._pairs: dict[_Key, _Pair] = {}
        self._recent: deque[datetime] = deque(maxlen=_REPORT_AT)

    def begin(self, name_key: str, address_key: str) -> Refusal | None:
        """Count one attempt as a failure, or refuse it.

        Returns:
            The refusal, or None when the password may be checked.
        """
        with self._guard:
            now = self._now()
            key = (name_key, address_key)
            pair = self._current(key, now)
            refused = None if pair is None else pair.locked(now)
            if refused is None:
                refused = self._hit(address_key, now)
            if refused is None:
                self._count(key, pair, now)
            return refused

    def fail(self, name_key: str, address_key: str) -> Refusal | None:
        """Keep the count `begin` took, because the password was wrong.

        Returns:
            The lock that is now active, or None.
        """
        with self._guard:
            now = self._now()
            self._report(now)
            pair = self._pairs.get((name_key, address_key))
            return None if pair is None else pair.locked(now)

    def succeed(self, name_key: str, address_key: str) -> None:
        """Forget the failures of this pair after a right password."""
        with self._guard:
            self._pairs.pop((name_key, address_key), None)

    def cancel(self, name_key: str, address_key: str) -> None:
        """Take back the count and the lock of an attempt that checked no password."""
        with self._guard:
            key = (name_key, address_key)
            pair = self._pairs.get(key)
            if pair is None:
                return
            pair.count -= 1
            pair.locked_until = None
            if pair.count == 0:
                del self._pairs[key]

    def sizes(self) -> tuple[int, int]:
        """Return how many addresses and how many pairs are held."""
        with self._guard:
            return len(self._hits), len(self._pairs)

    def _current(self, key: _Key, now: datetime) -> _Pair | None:
        """Return the pair, after dropping one whose failures are too old."""
        pair = self._pairs.get(key)
        if pair is not None and now - pair.last >= _FORGET:
            del self._pairs[key]
            return None
        return pair

    def _hit(self, address_key: str, now: datetime) -> Refusal | None:
        """Record one attempt from an address.

        Returns:
            The refusal when the address already made five in a minute, otherwise None.
        """
        stamps = self._hits.get(address_key)
        if stamps is None:
            _make_room(
                self._hits,
                self._max,
                stale=lambda held: now - held[-1] >= _WINDOW,
                rank=lambda held: (len(held), held[-1]),
            )
            stamps = self._hits[address_key] = deque()
        while stamps and now - stamps[0] >= _WINDOW:
            stamps.popleft()
        if len(stamps) >= _LIMIT:
            return Refusal("rate_limited", _seconds(_WINDOW - (now - stamps[0])))
        stamps.append(now)
        return None

    def _count(self, key: _Key, pair: _Pair | None, now: datetime) -> None:
        """Add one failure to the pair, and lock it from the fifth on."""
        if pair is None:
            room = _make_room(
                self._pairs,
                self._max,
                stale=lambda held: now - held.last >= _FORGET,
                rank=lambda held: (held.count, held.last),
                pinned=lambda held: held.locked(now) is not None,
            )
            if not room:
                return
            pair = self._pairs[key] = _Pair(now)
        pair.count += 1
        pair.last = now
        if pair.count >= _LOCK_AFTER:
            minutes = min(_CAP_MINUTES, 1 << min(pair.count - _LOCK_AFTER, _DOUBLINGS))
            pair.locked_until = now + timedelta(minutes=minutes)

    def _report(self, now: datetime) -> None:
        """Log a count, with no name, when an hour holds a hundred failures."""
        self._recent.append(now)
        if len(self._recent) == _REPORT_AT and now - self._recent[0] <= _REPORT_WITHIN:
            log("signin_failures_high", count=_REPORT_AT)
            self._recent.clear()


def _make_room[K, V](
    table: dict[K, V],
    limit: int,
    *,
    stale: Callable[[V], bool],
    rank: Callable[[V], tuple[int, datetime]],
    pinned: Callable[[V], bool] = lambda _held: False,
) -> bool:
    """Free one place: stale entries first, then the lowest rank. A pinned entry stays.

    Returns:
        True when the table has room for one more entry.
    """
    if len(table) >= limit:
        _drop(table, stale)
    if len(table) < limit:
        return True
    spare = {key: rank(held) for key, held in table.items() if not pinned(held)}
    if spare:
        del table[min(spare, key=spare.__getitem__)]
    return bool(spare)


def _drop[K, V](table: dict[K, V], stale: Callable[[V], bool]) -> None:
    """Delete every stale entry."""
    for key in [key for key, held in table.items() if stale(held)]:
        del table[key]


def _seconds(wait: timedelta) -> int:
    """Return a wait as whole seconds, never less than one."""
    return max(1, math.ceil(wait.total_seconds()))
