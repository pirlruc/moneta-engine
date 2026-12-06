"""Integer minor units. Floats are rejected, not rounded."""

from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from moneta_contracts.enums import ConfidenceBand

_MINOR = "expected an integer number of minor units"
_THRESHOLD_FLOOR = Decimal("0.85")
_MEDIUM_FLOOR = Decimal("0.5")


def minor_unit(value: object) -> int:
    """Accept only a real int. Booleans and floats are not money.

    Returns:
        The same integer.

    Raises:
        ValueError: The value is a bool or not an int.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(_MINOR)
    return value


Minor = Annotated[int, BeforeValidator(minor_unit)]
ShareBp = Annotated[int, BeforeValidator(minor_unit), Field(ge=0, le=10_000)]
CurrencyCode = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]


class Money(BaseModel):
    """An amount in one currency, stored as minor units."""

    model_config = ConfigDict(extra="forbid")

    amount_minor: Minor
    currency: CurrencyCode


def same_sign(total: int, part: int) -> bool:
    """Compare the sign of one part with the line total.

    Returns:
        True when `part` is 0 or has the same sign as `total`.
    """
    if part == 0:
        return True
    if total == 0:
        return False
    return (part > 0) == (total > 0)


def confidence_band(scope: Decimal, label: Decimal, threshold: Decimal) -> ConfidenceBand:
    """Band of a proposal. High requires both heads to clear the threshold.

    Returns:
        High, medium, or low.
    """
    if scope >= threshold and label >= threshold:
        return ConfidenceBand.HIGH
    if min(scope, label) >= _MEDIUM_FLOOR:
        return ConfidenceBand.MEDIUM
    return ConfidenceBand.LOW


def floor_threshold(candidate: Decimal) -> Decimal:
    """The high-confidence threshold never drops below 0.85.

    Returns:
        `candidate` when it is at least 0.85, otherwise 0.85.
    """
    if candidate < _THRESHOLD_FLOOR:
        return _THRESHOLD_FLOOR
    return candidate
