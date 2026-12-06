"""Money stays in minor units."""

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from moneta_contracts.enums import ConfidenceBand
from moneta_contracts.money import Money, confidence_band, floor_threshold, minor_unit, same_sign


def test_minor_unit_rejects_bool_and_float() -> None:
    """A boolean or a float is not a number of cents."""
    with pytest.raises(ValueError, match="minor"):
        minor_unit(True)
    with pytest.raises(ValueError, match="minor"):
        minor_unit(1.5)


def test_money_rejects_a_float_amount() -> None:
    """JSON that decoded as a float does not become cents."""
    with pytest.raises(ValidationError):
        Money.model_validate({"amount_minor": 1.0, "currency": "EUR"})


def test_same_sign() -> None:
    """Zero is allowed. A part cannot oppose the total."""
    assert same_sign(-100, 0)
    assert same_sign(-100, -40)
    assert not same_sign(-100, 40)
    assert not same_sign(0, 5)


def test_confidence_band_needs_both_heads() -> None:
    """High means scope and category both clear the threshold."""
    threshold = Decimal("0.9")
    assert confidence_band(Decimal("0.95"), Decimal("0.95"), threshold) is ConfidenceBand.HIGH
    assert confidence_band(Decimal("0.95"), Decimal("0.6"), threshold) is ConfidenceBand.MEDIUM
    assert confidence_band(Decimal("0.2"), Decimal("0.99"), threshold) is ConfidenceBand.LOW


def test_threshold_floor() -> None:
    """The calibrated threshold never falls below 0.85."""
    assert floor_threshold(Decimal("0.99")) == Decimal("0.99")
    assert floor_threshold(Decimal("0.5")) == Decimal("0.85")


@given(st.integers(min_value=-(10**12), max_value=10**12))
def test_money_round_trip(amount: int) -> None:
    """An integer amount survives validation unchanged."""
    parsed = Money.model_validate({"amount_minor": amount, "currency": "EUR"})
    assert parsed.amount_minor == amount
