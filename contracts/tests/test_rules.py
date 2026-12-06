"""Condition trees fail closed and name the JSON Pointer."""

from uuid import uuid4

import pytest

from moneta_contracts.errors import ContractInvalid
from moneta_contracts.rules import parse_match

_ACCOUNT = str(uuid4())


def _codes(error: ContractInvalid) -> list[str]:
    return [item.code for item in error.errors]


def test_plan_example_parses() -> None:
    """The documented tree is valid."""
    payload = {
        "all": [
            {"field": "description", "op": "contains", "value": "LOJA TESTE"},
            {
                "any": [
                    {"field": "account", "op": "in", "value": [_ACCOUNT]},
                    {"not": {"field": "amount", "op": "between", "value": [1000, 5000]}},
                ]
            },
        ]
    }
    assert parse_match(payload).tree == payload


def test_root_must_be_a_group() -> None:
    """A leaf at the root is rejected."""
    with pytest.raises(ContractInvalid) as caught:
        parse_match({"field": "sign", "op": "is", "value": "debit"})
    assert caught.value.errors[0].code == "root_must_be_group"
    assert caught.value.errors[0].pointer == "/match"


def test_depth_and_leaf_limits() -> None:
    """Nesting past four levels, and a 21st leaf, name the limit."""
    deep: dict[str, object] = {"field": "sign", "op": "is", "value": "debit"}
    for _ in range(4):
        deep = {"all": [deep]}
    with pytest.raises(ContractInvalid) as deep_error:
        parse_match(deep)
    assert "too_deep" in _codes(deep_error.value)

    leaves = [{"field": "sign", "op": "is", "value": "credit"} for _ in range(21)]
    with pytest.raises(ContractInvalid) as wide_error:
        parse_match({"all": leaves})
    assert wide_error.value.errors[0].pointer.startswith("/match/all/")
    assert wide_error.value.errors[0].code == "too_many_leaves"


def test_bad_operator_points_at_the_leaf() -> None:
    """An operator the field does not allow points at `op`."""
    with pytest.raises(ContractInvalid) as caught:
        parse_match({"all": [{"field": "amount", "op": "contains", "value": "x"}]})
    assert caught.value.errors[0].pointer == "/match/all/0/op"
    assert caught.value.errors[0].code == "unknown_operator"


def test_regex_length_and_reversed_bounds() -> None:
    """A long pattern and a reversed range are invalid values."""
    with pytest.raises(ContractInvalid) as long_error:
        parse_match({"any": [{"field": "merchant", "op": "regex", "value": "a" * 201}]})
    assert long_error.value.errors[0].pointer == "/match/any/0/value"

    with pytest.raises(ContractInvalid) as bounds:
        parse_match({"not": {"field": "day_of_month", "op": "between", "value": [20, 2]}})
    assert bounds.value.errors[0].code == "invalid_value"


def test_empty_group_and_unknown_key() -> None:
    """An empty group and an extra key are rejected."""
    with pytest.raises(ContractInvalid) as empty:
        parse_match({"all": []})
    assert empty.value.errors[0].code == "empty_group"
    with pytest.raises(ContractInvalid) as extra:
        parse_match({"all": [{"field": "sign", "op": "is", "value": "debit", "note": "x"}]})
    assert extra.value.errors[0].code == "unknown_key"


def test_negative_amount_is_absolute() -> None:
    """Amount conditions use a non-negative minor unit."""
    with pytest.raises(ContractInvalid) as caught:
        parse_match({"all": [{"field": "amount", "op": "gte", "value": -1}]})
    assert caught.value.errors[0].code == "invalid_value"
