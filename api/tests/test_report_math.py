"""Hand-computed report figures. No ledger is opened."""

from datetime import date
from uuid import uuid4

from moneta.reports.cashmath import card_status, cashback_gap, estimate, unexplained
from moneta.reports.columns import Slice
from moneta.reports.export_csv import _label, _money, format_money
from moneta.reports.figures import rate_bp
from moneta.reports.months import parse_month, span_ok, year_ok
from moneta.reports.settle import _add, _month, pair_of, share_on, transfer_minor

_MONTH = date(2099, 5, 1)


def test_rates_and_months_reject_a_bad_value() -> None:
    """A zero income has no rate, and a month outside the ledger years is refused."""
    assert rate_bp(3000, 0) == 0
    assert rate_bp(3000, 5000) == 6000
    assert parse_month("2099-04") == date(2099, 4, 1)
    assert parse_month("2099-13") is None
    assert parse_month("nope") is None
    assert year_ok(1999) is False
    assert span_ok(date(2099, 4, 2), date(2099, 4, 1)) is False


def test_a_long_period_is_refused_and_a_short_one_is_kept() -> None:
    """Ten years is the longest series."""
    assert span_ok(date(2000, 1, 1), date(2010, 1, 1)) is True
    assert span_ok(date(2000, 1, 1), date(2010, 2, 1)) is False


def test_cashback_cash_and_card_differences() -> None:
    """Estimates, unexplained cash, and the three card statuses."""
    assert estimate(-10000, None) == 0
    assert estimate(-10000, 300) == 300
    assert cashback_gap(250, 300) == -50
    assert unexplained(1500, 300) == 1200
    assert card_status(10000, None) == ("missing_statement", 10000)
    assert card_status(10000, -10000) == ("reconciled", 0)
    assert card_status(10000, -9000) == ("amount_mismatch", -1000)


def test_money_and_labels_format_both_dialects() -> None:
    """A minor amount keeps two decimal places, and a label falls back."""
    assert format_money(-3000, ".") == "-30.00"
    assert format_money(3000, ",") == "30,00"
    assert _money(True, ".") == ""
    assert _label({"en": "House", "pt-PT": "Casa"}, "en") == "House"
    assert _label({"pt-PT": "Casa"}, "en") == "Casa"
    assert _label("Casa", "en") == ""
    assert _label({}, "pt-PT") == ""


def test_a_pair_and_a_share_follow_the_date() -> None:
    """Two adults are a pair. A share starts on its date."""
    first, second = uuid4(), uuid4()
    assert pair_of(()) is None
    assert pair_of((first,)) is None
    assert pair_of((first, second, first)) == (first, second)
    assert pair_of((first, second, uuid4())) is None
    assert share_on(((date(2099, 6, 1), 5000),), date(2099, 5, 31)) == 0
    later = ((date(2099, 5, 1), 2500), (date(2099, 5, 20), 5000))
    assert share_on(later, date(2099, 5, 31)) == 5000


def test_one_month_subtracts_the_joint_share() -> None:
    """Income and transfers, minus own spending, minus half the joint total."""
    shares = ((date(2099, 5, 1), 5000),)
    assert _month(_parts(), _MONTH, "p1", shares) == 200
    assert transfer_minor(200, 100, 40) == -140


def test_an_adjustment_counts_only_between_the_pair() -> None:
    """Each direction adds, and a non-amount is ignored."""
    first, second = uuid4(), uuid4()
    assert _add((second, first, 100), (first, second), (0, 0)) == (100, 0)
    assert _add((first, second, 40), (first, second), (100, 0)) == (100, 40)
    assert _add((second, first, True), (first, second), (1, 2)) == (1, 2)
    assert _add((uuid4(), uuid4(), 5), (first, second), (1, 2)) == (1, 2)


def _parts() -> tuple[Slice, ...]:
    """A month with income, a transfer, own spending, and a joint expense.

    Returns:
        The slices. One later month must not change the May figure.
    """
    return (
        Slice(_MONTH, "p1", "income", "receitas", "none", False, 800),
        Slice(_MONTH, "p1", "transfer", "transferencias", "none", False, 200),
        Slice(_MONTH, "p1", "expense", "varias", "discretionary", False, -300),
        Slice(_MONTH, "joint", "expense", "casa", "fixed", True, -1000),
        Slice(date(2099, 6, 1), "joint", "expense", "casa", "fixed", True, -50),
    )
