"""Month arithmetic for reports. Dates stay on the first of the month."""

from datetime import date, timedelta

_FIRST = 2000
_LAST = 2100


def shift_month(day: date, count: int) -> date:
    """Move to the first of a month `count` months away.

    Returns:
        That date.
    """
    index = day.year * 12 + day.month - 1 + count
    year, month = divmod(index, 12)
    return date(year, month + 1, 1)


def month_end(day: date) -> date:
    """Return the last day of the month that contains `day`.

    Returns:
        That date.
    """
    return shift_month(day, 1) - timedelta(days=1)


def parse_month(text: str) -> date | None:
    """Read `YYYY-MM` inside the ledger years.

    Returns:
        The first of that month, or None when the text is not a month.
    """
    parts = text.split("-")
    if not _pair(parts):
        return None
    year = int(parts[0])
    month = int(parts[1])
    if not _in_range(year, month):
        return None
    return date(year, month, 1)


def _pair(parts: list[str]) -> bool:
    """Return whether the text is a year and a month.

    Returns:
        True for two numeric fields of the right width.
    """
    if len(parts) != 2:
        return False
    return _digits(parts[0], 4) and _digits(parts[1], 2)


def _digits(text: str, width: int) -> bool:
    """Return whether `text` is `width` digits.

    Returns:
        True for that shape.
    """
    return len(text) == width and text.isdigit()


def _in_range(year: int, month: int) -> bool:
    """Return whether the numbers are a ledger month.

    Returns:
        True for years 2000 through 2100 and months 1 through 12.
    """
    return year_ok(year) and 1 <= month <= 12


def iter_months(start: date, end: date) -> tuple[date, ...]:
    """List every month from `start` through `end`.

    Returns:
        The first day of each month.
    """
    cursor = date(start.year, start.month, 1)
    last = date(end.year, end.month, 1)
    found: list[date] = []
    while cursor <= last:
        found.append(cursor)
        cursor = shift_month(cursor, 1)
    return tuple(found)


def span_ok(start: date, end: date) -> bool:
    """Return whether a period is ordered and at most ten years.

    Returns:
        True when the report can build the series.
    """
    if start > end:
        return False
    width = (end.year - start.year) * 12 + end.month - start.month
    return width <= 120


def year_ok(year: int) -> bool:
    """Return whether a report year is inside the ledger years.

    Returns:
        True for 2000 through 2100.
    """
    return _FIRST <= year <= _LAST
