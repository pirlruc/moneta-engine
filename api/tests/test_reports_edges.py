"""Rows the report cannot read are left out of the totals."""

from datetime import date

from moneta.reports.ledger import _pending_amount, _slice

_START = date(2024, 1, 1)
_END = date(2024, 1, 31)


def test_unreadable_pending_cells_are_skipped() -> None:
    """A staged cell that is not a date and an amount is not counted."""
    assert _pending_amount("nope", _START, _END) is None
    assert _pending_amount({"value_date": "nope", "amount_minor": 1}, _START, _END) is None
    assert _pending_amount({"value_date": "2023-12-01", "amount_minor": 1}, _START, _END) is None
    assert _pending_amount({"value_date": "2024-02-01", "amount_minor": 1}, _START, _END) is None
    assert _pending_amount({"value_date": "2024-01-02", "amount_minor": True}, _START, _END) is None
    assert _pending_amount({"value_date": "2024-01-02"}, _START, _END) is None
    assert _pending_amount({"value_date": "2024-01-02", "amount_minor": 5}, _START, _END) == 5


def test_a_broken_joined_row_is_skipped() -> None:
    """A joined row without a date, an amount, or names is not a slice."""
    day = date(2024, 1, 2)
    assert _slice(()) is None
    assert _slice(("x", -10, "joint", "joint", "casa", "expense", "fixed", None)) is None
    assert _slice((day, True, "joint", "joint", "casa", "e", "fixed", None)) is None
    broken = (date(2024, 1, 2), -10, "joint", 1, "casa", "expense", "fixed", None)
    assert _slice(broken) is None
    placed = _slice((date(2024, 1, 2), -1000, "personal", "pa", "casa", "e", "fixed", None))
    assert placed is not None
    assert placed.scope == "pa"
    assert placed.legacy is False


def test_a_row_with_a_non_text_name_is_skipped() -> None:
    """A category name that is not text is not a slice."""
    day = date(2024, 1, 2)
    assert _slice((day, "10", "joint", "joint", "casa", "expense", "fixed", None)) is None
    assert _slice((day, -10, "joint", "joint", 1, "expense", "fixed", None)) is None
    assert _slice((day, -10, "joint", "joint", "casa", 1, "fixed", None)) is None
    assert _slice((day, -10, "joint", "joint", "casa", "expense", 1, None)) is None
    house = _slice((day, -1000, "joint", "joint", "casa", "expense", "fixed", "Despesas Casa"))
    assert house is not None
    assert house.scope == "joint"
    assert house.legacy is True
