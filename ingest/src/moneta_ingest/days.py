"""Day text in a caller-supplied format."""

from datetime import date, datetime


def parse_day(value: str, fmt: str) -> date:
    """Read a calendar day.

    Returns:
        The day.

    Raises:
        ValueError: The text does not match `fmt` or the year is out of range.
    """
    parsed = datetime.strptime(value.strip(), fmt).date()
    if not 2000 <= parsed.year <= 2100:
        raise ValueError("date")
    return parsed
