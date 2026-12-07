"""A stable split is proposed as ratios of the confirmed parts."""

from datetime import date
from decimal import Decimal

from moneta_classify.history import match_history
from moneta_classify.history_types import HistoryQuery, PastLine, PastPart

_WHEN = date(2024, 4, 1)


def _line(first: int, second: int) -> PastLine:
    """Two parts, casa then comida, on a debit."""
    parts = (
        PastPart("joint", "casa", None, first),
        PastPart("personal", "comida", None, second),
    )
    return PastLine("LOJA TESTE", "debit", _WHEN, parts)


def _ask(amount: int = -10_000) -> HistoryQuery:
    """The line being proposed."""
    return HistoryQuery("LOJA TESTE", "debit", amount, date(2023, 1, 1))


def test_fixed_amounts_scale_to_the_new_line() -> None:
    """Identical 6000/4000 parts come back in that ratio."""
    past = tuple(_line(-6000, -4000) for _ in range(3))
    hit = match_history(_ask(), past)
    assert hit is not None
    assert [part.amount_minor for part in hit.parts] == [-6000, -4000]
    assert hit.confidence == Decimal("0.300")
    half = match_history(_ask(-5000), past)
    assert half is not None
    assert [part.amount_minor for part in half.parts] == [-3000, -2000]


def test_one_cent_still_counts_as_fixed() -> None:
    """Amounts within a cent of the median are one split."""
    past = (_line(-6000, -4000), _line(-6001, -3999), _line(-5999, -4001))
    hit = match_history(_ask(), past)
    assert hit is not None
    assert [part.amount_minor for part in hit.parts] == [-6000, -4000]


def test_ratios_within_two_points_match() -> None:
    """A three-cent drift can still be a stable ratio."""
    past = (_line(-6000, -4000), _line(-6200, -3800), _line(-5800, -4200))
    hit = match_history(_ask(), past)
    assert hit is not None
    assert sum(part.amount_minor for part in hit.parts) == -10_000


def test_ratios_beyond_two_points_do_not_match() -> None:
    """More than two percentage points is not a stable split."""
    past = (_line(-6000, -4000), _line(-6300, -3700), _line(-5700, -4300))
    assert match_history(_ask(), past) is None


def test_four_fifths_is_enough_and_three_quarters_is_not() -> None:
    """The repeated split has to cover 80% of the merchant's lines."""
    same = tuple(_line(-6000, -4000) for _ in range(4))
    other = PastLine(
        "LOJA TESTE",
        "debit",
        _WHEN,
        (
            PastPart("joint", "viagem", None, -1000),
            PastPart("personal", "comida", None, -9000),
        ),
    )
    assert match_history(_ask(), same + (other,)) is not None
    assert match_history(_ask(), same[:3] + (other,)) is None


def test_a_zero_line_can_still_be_measured() -> None:
    """A line whose parts are zero does not break the ratio check."""
    past = (_line(0, 0), _line(-5000, -5000), _line(-9000, -1000))
    assert match_history(_ask(), past) is None
