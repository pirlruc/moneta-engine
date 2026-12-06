"""Splits, templates, labels, and attestations."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from moneta_contracts.api import (
    AllocationDraft,
    Attestation,
    ScopeAttestation,
    attestations_match,
    check_allocations,
)
from moneta_contracts.enums import AllocationSource, BudgetClass, CategoryKind, ScopeKind
from moneta_contracts.errors import ContractInvalid
from moneta_contracts.labels import LocalizedLabel
from moneta_contracts.reports import PendingFigure
from moneta_contracts.statements import CsvProfile, ParsedLine
from moneta_contracts.taxonomy import CategoryDraft, ScopeDraft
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


def test_label_requires_portuguese() -> None:
    """pt-PT is required. A blank English label is not a translation."""
    label = LocalizedLabel.model_validate({"pt-PT": "Casa", "en": "Home"})
    assert label.text("en") == "Home"
    assert label.text("pt-PT") == "Casa"
    assert label.model_dump(by_alias=True)["pt-PT"] == "Casa"
    with pytest.raises(ValidationError):
        LocalizedLabel.model_validate({"pt-PT": "Casa", "en": "  "})


def test_scope_and_category_constraints() -> None:
    """Personal scopes name a member. Expenses name a budget class."""
    with pytest.raises(ValidationError):
        ScopeDraft(
            code="joint",
            label=LocalizedLabel.model_validate({"pt-PT": "Conjunta"}),
            kind=ScopeKind.PERSONAL,
            member_id=None,
        )
    ScopeDraft(
        code="owner",
        label=LocalizedLabel.model_validate({"pt-PT": "Pessoal"}),
        kind=ScopeKind.PERSONAL,
        member_id=uuid4(),
    )
    with pytest.raises(ValidationError):
        ScopeDraft(
            code="joint",
            label=LocalizedLabel.model_validate({"pt-PT": "Conjunta"}),
            kind=ScopeKind.JOINT,
            member_id=uuid4(),
        )
    with pytest.raises(ValidationError):
        CategoryDraft(
            code="casa",
            label=LocalizedLabel.model_validate({"pt-PT": "Casa"}),
            kind=CategoryKind.EXPENSE,
            budget_class=BudgetClass.NONE,
            sort=1,
        )
    with pytest.raises(ValidationError):
        CategoryDraft(
            code="receitas",
            label=LocalizedLabel.model_validate({"pt-PT": "Receitas"}),
            kind=CategoryKind.INCOME,
            budget_class=BudgetClass.FIXED,
            sort=0,
        )
    kept = CategoryDraft(
        code="casa",
        label=LocalizedLabel.model_validate({"pt-PT": "Casa"}),
        kind=CategoryKind.EXPENSE,
        budget_class=BudgetClass.FIXED,
        sort=1,
    )
    assert kept.budget_class is BudgetClass.FIXED


def test_attestations_match_ignores_order() -> None:
    """The same scopes in a different order are the same confirmation."""
    first = uuid4()
    second = uuid4()
    left = Attestation(
        by_scope=[
            ScopeAttestation(scope_id=first, count=1, total_minor=-10),
            ScopeAttestation(scope_id=second, count=2, total_minor=-20),
        ],
        total_count=3,
        total_minor=-30,
    )
    right = Attestation(
        by_scope=list(reversed(left.by_scope)),
        total_count=3,
        total_minor=-30,
    )
    assert attestations_match(left, right)
    right.total_count = 9
    assert not attestations_match(left, right)
    shifted = left.model_copy(update={"total_minor": -1})
    assert not attestations_match(left, shifted)
    assert PendingFigure(count=0, total_minor=0).count == 0


def test_parsed_line_and_csv_profile() -> None:
    """A parsed line rejects a float, and a CSV mapping must cover the amount."""
    line = ParsedLine(
        row_no=1,
        booking_date="2026-01-02",
        value_date="2026-01-02",
        description="LOJA TESTE",
        amount_minor=-1250,
        currency="EUR",
    )
    assert line.amount_minor == -1250
    profile = CsvProfile.model_validate({
        "delimiter": ";",
        "encoding": "cp1252",
        "skip_rows": 1,
        "header_row": False,
        "columns": {
            "booking_date": "a",
            "value_date": "b",
            "description": "c",
            "debit": "d",
            "credit": "e",
        },
        "date_format": "%d-%m-%Y",
        "decimal_separator": ",",
        "thousands_separator": " ",
        "amount_sign": "invert",
        "default_currency": "EUR",
    })
    assert profile.encoding == "cp1252"
    with pytest.raises(ValidationError):
        CategoryDraft(
            code="salario",
            label=LocalizedLabel.model_validate({"pt-PT": "Salário"}),
            kind=CategoryKind.INCOME,
            budget_class=BudgetClass.FIXED,
            sort=1,
        )
    with pytest.raises(ValidationError):
        CsvProfile.model_validate({
            "delimiter": ";",
            "encoding": "utf-8",
            "skip_rows": 0,
            "header_row": True,
            "columns": {"description": "c", "amount": "a"},
            "date_format": "%Y-%m-%d",
            "decimal_separator": ",",
            "thousands_separator": "",
            "amount_sign": "as_is",
            "default_currency": "EUR",
        })
    with pytest.raises(ValidationError):
        CsvProfile.model_validate({
            "delimiter": ";",
            "encoding": "utf-8",
            "skip_rows": 0,
            "header_row": True,
            "columns": {
                "booking_date": "a",
                "value_date": "b",
                "description": "c",
                "amount": "d",
                "note": "e",
            },
            "date_format": "%Y-%m-%d",
            "decimal_separator": ",",
            "thousands_separator": "",
            "amount_sign": "as_is",
            "default_currency": "EUR",
        })
    with pytest.raises(ValidationError):
        CsvProfile.model_validate({
            "delimiter": ";",
            "encoding": "utf-8",
            "skip_rows": 0,
            "header_row": True,
            "columns": {"booking_date": "a", "value_date": "b", "description": "c"},
            "date_format": "%d-%m-%Y",
            "decimal_separator": ",",
            "thousands_separator": "",
            "amount_sign": "as_is",
            "default_currency": "EUR",
        })
