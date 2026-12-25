"""Read loosely typed JSON values. A value that does not parse is None, never an error."""

from datetime import date
from uuid import UUID


def day_of(value: object) -> date | None:
    """Read an ISO date.

    Returns:
        The day, or None when the value is not a date.
    """
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def uuid_of(value: object) -> UUID | None:
    """Read an identifier.

    Returns:
        The identifier, or None when the value is not one.
    """
    if not isinstance(value, str):
        return None
    try:
        return UUID(value)
    except ValueError:
        return None
