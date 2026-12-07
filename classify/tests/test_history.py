"""History proposals copy confirmed lines and do not register anything."""

from datetime import date
from decimal import Decimal

from moneta_classify.history import match_history
from moneta_classify.history_types import HistoryQuery, PastLine, PastPart
from moneta_contracts.enums import AllocationSource

_SINCE = date(2023, 1, 1)


def _part(
    scope: str,
    category: str,
    amount: int,
    subcategory: str | None = None,
) -> PastPart:
    """One confirmed part."""
    return PastPart(scope, category, subcategory, amount)


def _line(
    merchant: str,
    parts: tuple[PastPart, ...],
    *,
    sign: str = "debit",
    when: date = date(2024, 3, 1),
) -> PastLine:
    """One confirmed line."""
    return PastLine(merchant, sign, when, parts)


def _query(
    amount: int = -10_000,
    sign: str = "debit",
    merchant: str = "LOJA TESTE",
) -> HistoryQuery:
    """The line being proposed."""
    return HistoryQuery(merchant, sign, amount, _SINCE)


def test_two_lines_do_not_match() -> None:
    """Fewer than three lines produce no proposal."""
    part = _part("joint", "casa", -1000)
    past = (_line("LOJA TESTE", (part,)), _line("LOJA TESTE", (part,)))
    assert match_history(_query(-1000), past) is None


def test_three_identical_lines_use_the_whole_amount() -> None:
    """Three matching lines propose that label with confidence n/10."""
    part = _part("joint", "casa", -4000, "imi")
    past = tuple(_line("LOJA TESTE", (part,)) for _ in range(3))
    hit = match_history(_query(-2500), past)
    assert hit is not None
    assert hit.confidence == Decimal("0.300")
    assert hit.parts[0].amount_minor == -2500
    assert hit.parts[0].subcategory_code == "imi"
    assert hit.parts[0].source is AllocationSource.HISTORY
    assert sum(part.amount_minor for part in hit.parts) == -2500


def test_share_scales_the_confidence() -> None:
    """An 80% share of five lines is confidence 0.4, and of ten lines is 0.8."""
    same = _part("joint", "casa", -1000)
    other = _part("personal", "comida", -1000)
    four = tuple(_line("LOJA TESTE", (same,)) for _ in range(4)) + (_line("LOJA TESTE", (other,)),)
    eight = tuple(_line("LOJA TESTE", (same,)) for _ in range(8)) + tuple(
        _line("LOJA TESTE", (other,)) for _ in range(2)
    )
    first = match_history(_query(-1000), four)
    second = match_history(_query(-1000), eight)
    assert first is not None and first.confidence == Decimal("0.400")
    assert second is not None and second.confidence == Decimal("0.800")


def test_three_of_four_is_not_enough() -> None:
    """A 75% share does not propose a label."""
    same = _part("joint", "casa", -1000)
    other = _part("personal", "comida", -1000)
    past = tuple(_line("LOJA TESTE", (same,)) for _ in range(3)) + (_line("LOJA TESTE", (other,)),)
    assert match_history(_query(-1000), past) is None


def test_other_merchant_sign_and_window_are_ignored() -> None:
    """Only the same merchant and sign, on or after `since`, can vote."""
    part = _part("joint", "casa", -1000)
    past = (
        _line("LOJA TESTE", (part,), when=date(2022, 12, 31)),
        _line("OUTRA LOJA", (part,)),
        _line("LOJA TESTE", (part,), sign="credit"),
        _line("LOJA TESTE", (part,)),
        _line("LOJA TESTE", (part,)),
    )
    assert match_history(_query(-1000), past) is None
