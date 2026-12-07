"""Amount text used by the parsers."""

from decimal import Decimal

import pytest

from moneta_ingest.amounts import minor_from_number, parse_fx, parse_minor, parse_original


def test_grouped_amounts() -> None:
    """Group separators and a one-digit fraction become minor units."""
    assert parse_minor("-1.234,50", decimal=",", thousands=".") == -123450
    assert parse_minor("1 234,5", decimal=",", thousands=" ") == 123450
    assert parse_minor("+10", decimal=".", thousands="") == 1000


def test_a_number_cell_uses_its_decimal_text() -> None:
    """A spreadsheet number becomes minor units without a binary fraction."""
    assert minor_from_number(-1.5) == -150
    with pytest.raises(ValueError):
        minor_from_number(True)


def test_original_amount_and_rate() -> None:
    """The exchange cells split the original amount from the rate."""
    assert parse_original("-5,00USD") == (-500, "USD")
    assert parse_fx("1,10 (USD/EUR)") == Decimal("1.10")


def test_rejected_amount_shapes() -> None:
    """Groups, fractions, and a non-numeric spreadsheet value are rejected."""
    with pytest.raises(ValueError):
        parse_minor("12.3,50", decimal=",", thousands=".")
    with pytest.raises(ValueError):
        parse_minor("1234.567,00", decimal=",", thousands=".")
    with pytest.raises(ValueError):
        parse_minor("1,2,3", decimal=",", thousands="")
    with pytest.raises(ValueError):
        parse_minor("1,234", decimal=",", thousands="")
    assert parse_minor(",50", decimal=",", thousands="") == 50
    with pytest.raises(ValueError):
        minor_from_number(0.001)
    with pytest.raises(ValueError):
        parse_original("5 USD")
    with pytest.raises(ValueError):
        parse_fx("nope")
    with pytest.raises(ValueError):
        parse_minor("", decimal=",", thousands=".")
