"""Read raw leaf values. Invalid shapes become empty, which cannot match."""

from datetime import date


def as_text(value: object) -> str:
    """Return a string value.

    Returns:
        The string, or an empty string.
    """
    if isinstance(value, str):
        return value
    return ""


def as_whole(value: object) -> int:
    """Return an int, rejecting bool.

    Returns:
        The int, or zero.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value


def as_strings(value: object) -> tuple[str, ...]:
    """Read a list of strings.

    Returns:
        The strings. Other items are skipped.
    """
    if not isinstance(value, list):
        return ()
    return tuple(item for item in value if isinstance(item, str))


def as_pair(value: object) -> tuple[int, int]:
    """Read two integers.

    Returns:
        The bounds, or zeros when the value is not a pair.
    """
    if isinstance(value, list) and len(value) == 2:
        return as_whole(value[0]), as_whole(value[1])
    return 0, 0


def first_of(value: object) -> object:
    """Return the first of a pair.

    Returns:
        The first item, or None.
    """
    if isinstance(value, list) and value:
        return value[0]
    return None


def second_of(value: object) -> object:
    """Return the second of a pair.

    Returns:
        The second item, or None.
    """
    if isinstance(value, list) and len(value) > 1:
        return value[1]
    return None


def as_date(value: str) -> date:
    """Parse an ISO date.

    Returns:
        The date, or a fixed fallback when the text is not a date.
    """
    try:
        return date.fromisoformat(value)
    except ValueError:
        return date(1970, 1, 1)
