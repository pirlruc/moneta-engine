"""The limiter: bounded tables, one atomic step for each attempt, and a count in advance."""

from datetime import timedelta

import pytest

from auth_support import Clock
from moneta.auth.throttle import LoginThrottle, Refusal


def _miss(throttle: LoginThrottle, name: str = "ana", address: str = "a") -> Refusal | None:
    """Make one wrong attempt.

    Returns:
        The refusal before or after it.
    """
    refused = throttle.begin(name, address)
    if refused is not None:
        return refused
    return throttle.fail(name, address)


def test_the_fifth_failure_locks_the_pair_and_the_lock_grows(clock: Clock) -> None:
    """One minute, then two, and never more than sixty."""
    throttle = LoginThrottle(clock)
    for _ in range(4):
        assert _miss(throttle) is None
    waits = []
    for _ in range(9):
        clock.advance(seconds=61)
        refused = _miss(throttle)
        assert refused is not None
        waits.append(refused.retry_after)
        clock.advance(seconds=refused.retry_after)
    assert waits == [60, 120, 240, 480, 960, 1920, 3600, 3600, 3600]


def test_a_lock_belongs_to_one_name_and_one_address(clock: Clock) -> None:
    """A stranger cannot lock the owner out from another address."""
    throttle = LoginThrottle(clock)
    for _ in range(5):
        _miss(throttle, "ana", "stranger")
    assert throttle.begin("ana", "stranger") == Refusal("locked", 60)
    assert throttle.begin("ana", "home") is None


def test_the_address_limit_says_when_to_come_back(clock: Clock) -> None:
    """Five attempts a minute, whatever the names."""
    throttle = LoginThrottle(clock)
    for number in range(5):
        _miss(throttle, f"name-{number}")
        clock.advance(seconds=2)
    assert throttle.begin("another", "a") == Refusal("rate_limited", 50)


def test_failures_are_forgotten_after_a_day(clock: Clock) -> None:
    """Four failures, 25 hours, one failure: not locked."""
    throttle = LoginThrottle(clock)
    for _ in range(4):
        _miss(throttle)
    clock.advance(hours=25)
    assert _miss(throttle) is None


def test_a_success_clears_the_pair(clock: Clock) -> None:
    """The next failure is the first one again."""
    throttle = LoginThrottle(clock)
    for _ in range(4):
        _miss(throttle)
    clock.advance(minutes=2)
    assert throttle.begin("ana", "a") is None
    throttle.succeed("ana", "a")
    assert _miss(throttle) is None


def test_a_cancelled_attempt_is_not_counted(clock: Clock) -> None:
    """An error of the service takes back the count and the lock it set."""
    throttle = LoginThrottle(clock)
    for _ in range(4):
        _miss(throttle)
    clock.advance(minutes=2)
    for _ in range(2):
        assert throttle.begin("ana", "a") is None
        throttle.cancel("ana", "a")
    throttle.cancel("ana", "never-began")


def test_the_tables_stay_bounded_and_keep_an_active_lock(clock: Clock) -> None:
    """With three entries at most, the locked pair survives a flood of new ones."""
    throttle = LoginThrottle(clock, max_entries=3)
    for _ in range(5):
        _miss(throttle, "ana", "stranger")
    for number in range(20):
        clock.advance(seconds=1)
        _miss(throttle, f"name-{number}", f"address-{number}")
        assert max(throttle.sizes()) <= 3
    refused = throttle.begin("ana", "stranger")
    assert refused is not None
    assert refused.code == "locked"


def test_a_table_full_of_locks_records_nothing_new(clock: Clock) -> None:
    """The address limit still applies to the pair that is not recorded."""
    throttle = LoginThrottle(clock, max_entries=1)
    for _ in range(5):
        _miss(throttle, "ana", "first")
    clock.advance(seconds=1)
    for _ in range(5):
        assert _miss(throttle, "bea", "second") is None
    refused = throttle.begin("bea", "second")
    assert refused is not None
    assert refused.code == "rate_limited"
    throttle.succeed("bea", "second")
    throttle.cancel("bea", "second")
    assert throttle.sizes() == (1, 1)


def test_many_failures_are_reported_once_without_a_name(
    clock: Clock, capsys: pytest.CaptureFixture[str]
) -> None:
    """A hundred failures in an hour is one event with a count."""
    throttle = LoginThrottle(clock)
    for number in range(99):
        _miss(throttle, f"name-{number}", f"address-{number}")
    assert capsys.readouterr().err == ""
    _miss(throttle, "name-99", "address-99")
    assert capsys.readouterr().err == '{"event": "signin_failures_high", "count": 100}\n'
    clock.advance(hours=2)
    for number in range(99):
        _miss(throttle, f"late-{number}", f"late-{number}")
        clock.advance(seconds=timedelta(minutes=2).total_seconds())
    assert capsys.readouterr().err == ""


def test_a_full_table_drops_old_entries_first(clock: Clock) -> None:
    """Entries past their window or their day make room without ranking the rest."""
    throttle = LoginThrottle(clock, max_entries=2)
    _miss(throttle, "ana", "first")
    _miss(throttle, "bea", "second")
    clock.advance(hours=25)
    _miss(throttle, "cai", "third")
    assert throttle.sizes() == (1, 1)
