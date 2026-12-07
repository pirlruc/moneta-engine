"""Threshold selection on scored lines."""

from datetime import date
from decimal import Decimal

from moneta_classify.evaluate import Judgement, months_before, select_threshold, time_split
from moneta_classify.model_samples import sample_line


def _judgement(scope: str, label: str, scope_ok: bool, label_ok: bool) -> Judgement:
    """One scored validation line."""
    return Judgement(Decimal(scope), Decimal(label), scope_ok, label_ok)


def test_threshold_stays_when_the_floor_is_already_precise() -> None:
    """Ten correct lines at 0.90 keep the floor."""
    precise = tuple(_judgement("0.90", "0.90", True, True) for _ in range(10))
    assert select_threshold(precise) == Decimal("0.850")


def test_threshold_rises_to_drop_one_wrong_line() -> None:
    """A wrong line at 0.899 pushes the threshold to 0.900."""
    mixed = tuple(_judgement("0.99", "0.99", True, True) for _ in range(9))
    mixed += (_judgement("0.99", "0.899", True, False),)
    assert select_threshold(mixed) == Decimal("0.900")


def test_threshold_floor_holds_when_nothing_is_precise() -> None:
    """Empty input and uniformly wrong lines both stay at 0.85."""
    hopeless = tuple(_judgement("0.99", "0.99", False, False) for _ in range(10))
    assert select_threshold(()) == Decimal("0.850")
    assert select_threshold(hopeless) == Decimal("0.850")


def test_exact_target_is_accepted() -> None:
    """Precision of 0.97 at the floor is enough."""
    rows = tuple(_judgement("0.90", "0.90", True, True) for _ in range(97))
    rows += tuple(_judgement("0.90", "0.90", False, False) for _ in range(3))
    assert select_threshold(rows) == Decimal("0.850")


def test_months_before_clamps_to_the_month_length() -> None:
    """A 31st maps to the last day of a shorter month."""
    assert months_before(date(2024, 8, 31), 6) == date(2024, 2, 29)
    assert months_before(date(2023, 3, 31), 1) == date(2023, 2, 28)


def test_the_cut_day_stays_in_validation() -> None:
    """Training is strictly before the day six months prior to the latest line."""
    train, valid = time_split((
        sample_line("LOJA CASA", "joint", "casa", date(2024, 6, 14)),
        sample_line("LOJA CASA", "joint", "casa", date(2024, 6, 15)),
        sample_line("LOJA CASA", "joint", "casa", date(2024, 12, 15)),
    ))
    assert [sample.value_date for sample in train] == [date(2024, 6, 14)]
    assert [sample.value_date for sample in valid] == [date(2024, 6, 15), date(2024, 12, 15)]
