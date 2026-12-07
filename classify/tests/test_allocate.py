"""Allocation sums to the line. These parts are synthetic proposals, not a ledger."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from moneta_classify.splitter import allocate, apply_template
from moneta_contracts.api import check_allocations
from moneta_contracts.enums import AllocationSource
from moneta_contracts.errors import ContractInvalid
from moneta_contracts.money import same_sign
from moneta_contracts.templates import (
    FixedPart,
    PercentPart,
    RatioPart,
    RemainderPart,
    TemplatePart,
)

_LABELS = {"scope_code": "joint", "category_code": "casa"}


def test_a_fixed_part_keeps_the_line_sign() -> None:
    """A fixed amount is applied with the line's sign and the remainder takes the rest."""
    parts: list[TemplatePart] = [_fixed(10_000, "imi_a"), _remainder("imi_b")]
    assert allocate(-25_000, parts) == [-10_000, -15_000]
    assert allocate(25_000, parts) == [10_000, 15_000]


def test_the_school_remainder_follows_the_fixed_fee() -> None:
    """A fixed fee and a remainder cover a synthetic line."""
    parts: list[TemplatePart] = [_fixed(3_500, "creche"), _remainder("anuidade")]
    drafts = apply_template(-10_000, parts)
    check_allocations(-10_000, drafts)
    assert [item.amount_minor for item in drafts] == [-3_500, -6_500]
    assert drafts[0].source is AllocationSource.TEMPLATE
    assert drafts[0].subcategory_code == "creche"


def test_an_equal_tie_goes_to_the_earlier_part() -> None:
    """One spare unit is given to the first of the equal shares."""
    halves: list[TemplatePart] = [_percent(5_000), _percent(5_000)]
    thirds: list[TemplatePart] = [_ratio(1), _ratio(1), _ratio(1)]
    assert allocate(1, halves) == [1, 0]
    assert allocate(-1, halves) == [-1, 0]
    assert allocate(1, thirds) == [1, 0, 0]
    assert allocate(100, [_percent(3_333), _percent(3_333), _percent(3_334)]) == [33, 33, 34]


def test_a_zero_line_allocates_zeros() -> None:
    """A zero line has zero parts."""
    assert allocate(0, [_remainder("imi_a")]) == [0]


def test_fixed_parts_larger_than_the_line_are_rejected() -> None:
    """Fixed parts cannot exceed the line."""
    parts: list[TemplatePart] = [_fixed(10_000, "imi_a"), _remainder("imi_b")]
    with pytest.raises(ContractInvalid) as caught:
        allocate(5_000, parts)
    assert caught.value.errors[0].code == "fixed_exceeds"


def test_a_gap_without_a_remainder_is_rejected() -> None:
    """Fixed parts that do not cover the line need a remainder."""
    with pytest.raises(ContractInvalid) as caught:
        allocate(5_000, [_fixed(1_000, "imi_a")])
    assert caught.value.errors[0].code == "unallocated"


def test_an_empty_template_is_rejected() -> None:
    """A template needs a part."""
    with pytest.raises(ContractInvalid) as caught:
        allocate(1, [])
    assert caught.value.errors[0].code == "empty"


def test_labels_travel_with_the_proposal() -> None:
    """The draft keeps the template's scope, category, and tags."""
    part = PercentPart.model_validate({
        "part": "percent",
        "bp": 10_000,
        "scope_code": "personal",
        "category_code": "casa",
        "tags": ["fuel"],
    })
    draft = apply_template(-400, [part])[0]
    assert draft.scope_code == "personal"
    assert draft.tags == ["fuel"]
    assert draft.amount_minor == -400


def _cases() -> st.SearchStrategy[tuple[int, list[TemplatePart]]]:
    """Build templates that the contract already accepts.

    Returns:
        A total and its parts.
    """
    total = st.integers(min_value=-100_000, max_value=100_000)
    return total.flatmap(_kinds)


def _kinds(total: int) -> st.SearchStrategy[tuple[int, list[TemplatePart]]]:
    """Choose one valid shape for a total.

    Returns:
        The total paired with parts.
    """
    paired = st.tuples(st.just(total), _percent_parts())
    weighted = st.tuples(st.just(total), _ratio_parts())
    fixed = st.tuples(st.just(total), _fixed_parts(total))
    rest = st.tuples(st.just(total), _percent_rest())
    return st.one_of(paired, weighted, fixed, rest)


@st.composite
def _percent_parts(draw: st.DrawFn) -> list[TemplatePart]:
    """Draw percents that sum to 10000 basis points.

    Returns:
        The parts.
    """
    count = draw(st.integers(min_value=1, max_value=4))
    left = 10_000
    parts: list[TemplatePart] = []
    for _index in range(count - 1):
        bp = draw(st.integers(min_value=0, max_value=left))
        parts.append(_percent(bp))
        left -= bp
    parts.append(_percent(left))
    return parts


@st.composite
def _ratio_parts(draw: st.DrawFn) -> list[TemplatePart]:
    """Draw one to four positive weights.

    Returns:
        The parts.
    """
    count = draw(st.integers(min_value=1, max_value=4))
    weights = draw(st.lists(st.integers(min_value=1, max_value=30), min_size=count, max_size=count))
    return [_ratio(weight) for weight in weights]


@st.composite
def _fixed_parts(draw: st.DrawFn, total: int) -> list[TemplatePart]:
    """Draw fixed parts that fit in the line, then a remainder.

    Returns:
        The parts.
    """
    budget = abs(total)
    count = draw(st.integers(min_value=1, max_value=3))
    parts: list[TemplatePart] = []
    for _index in range(count):
        minor = draw(st.integers(min_value=0, max_value=budget))
        parts.append(_fixed(minor, "imi_a"))
        budget -= minor
    parts.append(_remainder("imi_b"))
    return parts


@st.composite
def _percent_rest(draw: st.DrawFn) -> list[TemplatePart]:
    """Draw percents that leave a share for a remainder.

    Returns:
        The parts.
    """
    count = draw(st.integers(min_value=1, max_value=3))
    left = 10_000
    parts: list[TemplatePart] = []
    for _index in range(count):
        bp = draw(st.integers(min_value=0, max_value=left))
        parts.append(_percent(bp))
        left -= bp
    parts.append(_remainder("imi_b"))
    return parts


def _fixed(minor: int, subcategory: str) -> FixedPart:
    """Build a fixed part.

    Returns:
        The part.
    """
    body = {"part": "fixed", "minor": minor, "subcategory_code": subcategory, **_LABELS}
    return FixedPart.model_validate(body)


def _percent(bp: int) -> PercentPart:
    """Build a percent part.

    Returns:
        The part.
    """
    return PercentPart.model_validate({"part": "percent", "bp": bp, **_LABELS})


def _ratio(weight: int) -> RatioPart:
    """Build a ratio part.

    Returns:
        The part.
    """
    return RatioPart.model_validate({"part": "ratio", "weight": weight, **_LABELS})


def _remainder(subcategory: str) -> RemainderPart:
    """Build a remainder part.

    Returns:
        The part.
    """
    body = {"part": "remainder", "subcategory_code": subcategory, **_LABELS}
    return RemainderPart.model_validate(body)


@given(_cases())
def test_allocated_parts_sum_to_the_line(case: tuple[int, list[TemplatePart]]) -> None:
    """Every generated template sums to the line and keeps its sign."""
    total, parts = case
    amounts = allocate(total, parts)
    drafts = apply_template(total, parts)
    assert sum(amounts) == total
    assert all(same_sign(total, amount) for amount in amounts)
    check_allocations(total, drafts)
