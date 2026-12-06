"""Amount, currency, day, and date checks for one rule leaf."""

from datetime import date

from moneta_contracts.errors import join_pointer
from moneta_contracts.money import minor_unit
from moneta_contracts.rule_limits import _MAX_IN, _Walk


def _in_list(value: object, pointer: str, walk: _Walk, message: str) -> list[object] | None:
    """Return a short non-empty list, or record that the value is not one."""
    if isinstance(value, list) and value and len(value) <= _MAX_IN:
        return list(value)
    walk.add(pointer, "invalid_value", message)
    return None


def _currency_code(item: object) -> bool:
    """Accept a three-letter uppercase ISO currency code.

    Returns:
        Whether `item` is that code.
    """
    if not isinstance(item, str) or len(item) != 3:
        return False
    return item.isalpha() and item.isupper()


def _check_currencies(value: object, pointer: str, walk: _Walk) -> None:
    """Require one to fifty ISO currency codes."""
    items = _in_list(value, pointer, walk, "in accepts 1 to 50 currency codes")
    if items is None:
        return
    for index, item in enumerate(items):
        if not _currency_code(item):
            walk.add(join_pointer(pointer, str(index)), "invalid_value", "expected an ISO currency")


def _whole_number(value: object) -> int | None:
    """Return the int, rejecting bools."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _outside_month(low: int, high: int) -> bool:
    """Test a day-of-month bound.

    Returns:
        Whether `low` or `high` falls outside 1..31.
    """
    return low < 1 or high > 31


def _check_bounds(low: object, high: object, pointer: str, walk: _Walk, *, day: bool) -> None:
    """Require an ordered pair of integers, and a day in 1..31."""
    low_int = _whole_number(low)
    high_int = _whole_number(high)
    if low_int is None or high_int is None:
        walk.add(pointer, "invalid_value", "between needs two integers")
        return
    if low_int > high_int:
        walk.add(pointer, "invalid_value", "the lower bound is above the upper bound")
        return
    if day and _outside_month(low_int, high_int):
        walk.add(pointer, "invalid_value", "day of month is 1 to 31")


def _check_between(value: object, pointer: str, walk: _Walk, *, day: bool) -> None:
    """Require a two-item list and check its bounds."""
    if not isinstance(value, list) or len(value) != 2:
        walk.add(pointer, "invalid_value", "between needs two bounds")
        return
    _check_bounds(value[0], value[1], pointer, walk, day=day)


def _parse_date(value: object, pointer: str, walk: _Walk) -> date | None:
    """Parse one ISO date, or record that the value is not one.

    Returns:
        The date, or None when the value was rejected.
    """
    if not isinstance(value, str):
        walk.add(pointer, "invalid_value", "expected an ISO date")
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        walk.add(pointer, "invalid_value", "expected an ISO date")
        return None


def _check_date_span(value: object, pointer: str, walk: _Walk) -> None:
    """Require two ordered ISO dates."""
    if not isinstance(value, list) or len(value) != 2:
        walk.add(pointer, "invalid_value", "between needs two dates")
        return
    parsed = [
        _parse_date(item, join_pointer(pointer, str(index)), walk)
        for index, item in enumerate(value)
    ]
    dates = [item for item in parsed if item is not None]
    if len(dates) != 2:
        return
    if dates[0] > dates[1]:
        walk.add(pointer, "invalid_value", "the lower bound is above the upper bound")


def _check_dates(value: object, op: str, pointer: str, walk: _Walk) -> None:
    """Check one date, or a date span when the operator is between."""
    if op == "between":
        _check_date_span(value, pointer, walk)
        return
    _parse_date(value, pointer, walk)


def _reject_negative_bounds(value: object, pointer: str, walk: _Walk) -> None:
    """Record an error when an amount bound is negative."""
    if not isinstance(value, list):
        return
    for item in value:
        if isinstance(item, int) and not isinstance(item, bool) and item < 0:
            walk.add(pointer, "invalid_value", "amount conditions use the absolute value")
            return


def _check_amount(op: str, value: object, pointer: str, walk: _Walk) -> None:
    """Require a non-negative minor-unit amount."""
    if op == "between":
        _check_between(value, pointer, walk, day=False)
        _reject_negative_bounds(value, pointer, walk)
        return
    try:
        minor_unit(value)
    except ValueError:
        walk.add(pointer, "invalid_value", "amount is integer minor units")
        return
    if isinstance(value, int) and value < 0:
        walk.add(pointer, "invalid_value", "amount conditions use the absolute value")
