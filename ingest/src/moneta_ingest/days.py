"""Day text in a caller-supplied format, and Excel 1900 serials."""

from datetime import date, datetime, timedelta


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


def serial_day(value: float) -> date:
    """Read an Excel 1900-system serial as a calendar day.

    Returns:
        The day.

    Raises:
        ValueError: The serial does not fit a calendar day.
    """
    whole = int(value)
    if whole >= 60:
        whole -= 1
    try:
        return date(1899, 12, 31) + timedelta(days=whole)
    except OverflowError:
        raise ValueError("date") from None
