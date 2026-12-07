"""Amount text. Digits are counted; floats are not used."""

import re
from collections.abc import Callable
from decimal import Decimal

from moneta_ingest.errors import ParseError

_ORIGINAL = re.compile(r"^(-?\d+(?:\.\d{3})*,\d{2})([A-Z]{3})$")
_FX = re.compile(r"^(\d+,\d+) \(([A-Z]{3})/([A-Z]{3})\)$")


def parse_minor(text: str, *, decimal: str, thousands: str) -> int:
    """Read a major-unit amount as minor units.

    Returns:
        The signed number of minor units.

    Raises:
        ValueError: The text is not a grouped amount.
    """
    cleaned = text.strip().replace("\xa0", "")
    if cleaned == "":
        raise ValueError("amount")
    sign, cleaned = _sign(cleaned)
    if thousands:
        cleaned = _drop_groups(cleaned, thousands, decimal)
    major, frac = _parts(cleaned, decimal)
    return sign * (int(major) * 100 + int(frac))


def minor_from_number(value: object) -> int:
    """Read a whole number of minor units from a spreadsheet number.

    Returns:
        The signed number of minor units.

    Raises:
        ValueError: The value is a bool or not a whole number of minor units.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("amount")
    cents = Decimal(str(value)).scaleb(2)
    if cents != cents.to_integral_value():
        raise ValueError("amount")
    return int(cents)


def parse_original(text: str) -> tuple[int, str]:
    """Read an original amount and its currency from one cell.

    Returns:
        The minor units and the currency code.

    Raises:
        ValueError: The cell does not match the amount-and-currency form.
    """
    found = _ORIGINAL.match(text.strip())
    if found is None:
        raise ValueError("amount")
    return parse_minor(found.group(1), decimal=",", thousands="."), found.group(2)


def parse_fx(text: str) -> Decimal:
    """Read an exchange rate.

    Returns:
        The rate.

    Raises:
        ValueError: The cell does not match the rate form.
    """
    found = _FX.match(text.strip())
    if found is None:
        raise ValueError("fx")
    return Decimal(found.group(1).replace(",", "."))


def parse_or_none[T](text: str, reader: Callable[[str], T], row: int, column: str) -> T | None:
    """Parse a cell, treating an empty cell as absent.

    Returns:
        The parsed value, or None when the cell is empty.

    Raises:
        ParseError: The cell is present and the reader rejects it.
    """
    if text == "":
        return None
    try:
        return reader(text)
    except ValueError:
        raise ParseError("bad_amount", row, column) from None


def _sign(text: str) -> tuple[int, str]:
    """Split a leading ASCII sign.

    Returns:
        The sign and the remaining text.
    """
    if text.startswith("-"):
        return -1, text[1:].strip()
    if text.startswith("+"):
        return 1, text[1:].strip()
    return 1, text


def _drop_groups(text: str, thousands: str, decimal: str) -> str:
    """Remove group separators from the major part.

    Returns:
        The amount without group separators.

    Raises:
        ValueError: A group is not three digits.
    """
    head, sep, tail = text.partition(decimal)
    pieces = head.split(thousands)
    if len(pieces) == 1:
        return text
    if not pieces[0].isdigit() or not 1 <= len(pieces[0]) <= 3:
        raise ValueError("amount")
    if any(len(piece) != 3 or not piece.isdigit() for piece in pieces[1:]):
        raise ValueError("amount")
    return "".join(pieces) + sep + tail


def _parts(text: str, decimal: str) -> tuple[str, str]:
    """Split a major part and a two-digit fraction.

    Returns:
        The major digits and two fraction digits.

    Raises:
        ValueError: The fraction or the major part is not decimal digits.
    """
    if text.count(decimal) > 1:
        raise ValueError("amount")
    if decimal in text:
        major, frac = text.split(decimal)
        if not frac.isdigit() or not 1 <= len(frac) <= 2:
            raise ValueError("amount")
        frac = frac.ljust(2, "0")
    else:
        major, frac = text, "00"
    if major == "":
        major = "0"
    if not major.isdigit():
        raise ValueError("amount")
    return major, frac
