"""One allocation fact the monthly reports can add up."""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Slice:
    """A signed amount already placed in a month, scope, and category."""

    month: date
    scope: str
    kind: str
    code: str
    budget: str
    legacy: bool
    amount_minor: int


def month_of(day: date) -> date:
    """Return the first day of the month that contains `day`.

    Returns:
        That date.
    """
    return date(day.year, day.month, 1)


def stamp(day: date) -> str:
    """Return a month as `YYYY-MM`.

    Returns:
        The text.
    """
    return f"{day.year:04d}-{day.month:02d}"
