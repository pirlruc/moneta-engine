"""Leaf value types and classify actions."""

import pytest
from pydantic import ValidationError

from moneta_contracts.errors import ContractInvalid
from moneta_contracts.rules import ClassifyAction, TagAction, parse_match


def test_leaf_values_are_typed() -> None:
    """Dates, currencies, account ids, and presence operators keep their types."""
    parse_match({"all": [{"field": "value_date", "op": "gte", "value": "2026-01-01"}]})
    parse_match({"all": [{"field": "original_currency", "op": "is_not_set"}]})
    samples = [
        {"all": [{"field": "original_currency", "op": "is_set", "value": "EUR"}]},
        {"all": [{"field": "account", "op": "in", "value": ["not-a-uuid"]}]},
        {"all": [{"field": "account", "op": "in", "value": [1]}]},
        {"all": [{"field": "original_currency", "op": "in", "value": ["eur"]}]},
        {"all": [{"field": "original_currency", "op": "in", "value": ["EU"]}]},
        {"all": [{"field": "original_currency", "op": "in", "value": ["E1"]}]},
        {"all": [1]},
        {"all": [{"all": [], "field": "sign"}]},
        {"all": [{"field": "sign", "op": "is", "value": "both"}]},
        {"all": [{"field": "value_date", "op": "between", "value": ["2026-05-02", "2026-01-01"]}]},
        {"all": [{"field": "value_date", "op": "gte", "value": 1}]},
        {"all": [{"field": "amount", "op": "between", "value": [5, -1]}]},
        {"all": [{"field": "amount", "op": "between", "value": 5}]},
        {"all": [{"field": "day_of_month", "op": "between", "value": [1, 40]}]},
        {"all": [{"field": "merchant", "op": "in", "value": []}]},
        {"all": [{"field": "txn_type", "op": "in", "value": ["nope"]}]},
        {"not": "debit"},
        {"all": [{"field": "merchant", "op": "in", "value": ["", "shop"]}]},
        {"all": [{"field": "txn_type", "op": "in", "value": []}]},
        {"all": [{"field": "account_kind", "op": "in", "value": "checking"}]},
        {"all": [{"field": "account", "op": "in", "value": []}]},
        {"all": [{"field": "original_currency", "op": "in", "value": []}]},
        {"all": [{"field": "amount", "op": "between", "value": ["a", 1]}]},
        {"all": [{"field": "amount", "op": "between", "value": [1, "b"]}]},
        {"all": [{"field": "value_date", "op": "between", "value": ["2026-01-01"]}]},
        {"all": [{"field": "value_date", "op": "gte", "value": "2026-13-40"}]},
        {"all": [{"field": "amount", "op": "gte", "value": "5"}]},
        {"all": [{"field": "amount", "op": "gte", "value": -1}]},
        {"all": [{"field": 1, "op": "is"}]},
        {"all": [{"field": "nope", "op": "is"}]},
        {"all": [{"field": "sign", "op": "is"}]},
    ]
    parse_match({"all": [{"field": "original_currency", "op": "in", "value": ["EUR"]}]})
    parse_match({
        "all": [{"field": "value_date", "op": "between", "value": ["2026-01-01", "2026-01-31"]}]
    })
    samples.append({
        "all": [{"field": "value_date", "op": "between", "value": ["2026-01-01", "nope"]}]
    })
    parse_match({"all": [{"field": "amount", "op": "gte", "value": 100}]})
    with pytest.raises(ContractInvalid):
        parse_match({"all": [{"field": "sign", "op": "is", "value": "debit"} for _ in range(22)]})
    for payload in samples:
        with pytest.raises(ContractInvalid):
            parse_match(payload)


def test_classify_action_requires_a_category_code() -> None:
    """A classify action names a category code, not a free label."""
    action = ClassifyAction.model_validate({
        "type": "classify",
        "category_code": "alimentacao",
        "tags": [],
    })
    assert action.category_code == "alimentacao"
    with pytest.raises(ValidationError):
        TagAction.model_validate({"type": "tag", "tags": []})
