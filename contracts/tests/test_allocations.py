"""Splits, templates, labels, and attestations."""

import pytest

from moneta_contracts.api import (
    AllocationDraft,
    check_allocations,
)
from moneta_contracts.enums import AllocationSource
from moneta_contracts.errors import ContractInvalid
from moneta_contracts.templates import (
    FixedPart,
    PercentPart,
    RatioPart,
    RemainderPart,
    TemplatePart,
    check_template,
)


def _part(amount: int) -> AllocationDraft:
    return AllocationDraft(
        amount_minor=amount,
        scope_code="joint",
        category_code="alimentacao",
        source=AllocationSource.MANUAL,
    )


def test_allocations_must_sum_and_share_a_sign() -> None:
    """Parts add up to the line and do not flip its sign."""
    check_allocations(-300, [_part(-100), _part(-200)])
    with pytest.raises(ContractInvalid) as mismatch:
        check_allocations(-300, [_part(-100)])
    assert mismatch.value.errors[-1].code == "allocation_sum_mismatch"
    with pytest.raises(ContractInvalid) as sign:
        check_allocations(-300, [_part(300)])
    assert sign.value.errors[0].code == "sign"
    with pytest.raises(ContractInvalid) as empty:
        check_allocations(0, [])
    assert empty.value.errors[0].code == "empty"


def test_template_percent_rules() -> None:
    """Percents sum to 10000 unless a remainder or ratios take the rest."""
    labels = {"scope_code": "joint", "category_code": "casa"}
    whole = [
        PercentPart.model_validate({"part": "percent", "bp": 10_000, **labels}),
    ]
    check_template(whole)
    with_rest: list[TemplatePart] = [
        PercentPart.model_validate({"part": "percent", "bp": 2500, **labels}),
        RemainderPart.model_validate({"part": "remainder", **labels}),
    ]
    check_template(with_rest)
    with pytest.raises(ContractInvalid):
        check_template([PercentPart.model_validate({"part": "percent", "bp": 1000, **labels})])
    fixed = FixedPart.model_validate({"part": "fixed", "minor": 3500, **labels})
    assert fixed.minor == 3500
    weights = [
        RatioPart.model_validate({"part": "ratio", "weight": 1, **labels}),
        RatioPart.model_validate({"part": "ratio", "weight": 2, **labels}),
    ]
    check_template(weights)
    with pytest.raises(ContractInvalid):
        check_template([])
    with pytest.raises(ContractInvalid):
        check_template([
            RemainderPart.model_validate({"part": "remainder", **labels}),
            RemainderPart.model_validate({"part": "remainder", **labels}),
        ])
    with pytest.raises(ContractInvalid):
        check_template([
            PercentPart.model_validate({"part": "percent", "bp": 1000, **labels}),
            RatioPart.model_validate({"part": "ratio", "weight": 1, **labels}),
        ])
    with pytest.raises(ContractInvalid):
        check_template([
            PercentPart.model_validate({"part": "percent", "bp": 6000, **labels}),
            PercentPart.model_validate({"part": "percent", "bp": 6000, **labels}),
        ])
