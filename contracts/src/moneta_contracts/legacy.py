"""Rows read from a legacy workbook. The ledger is unchanged."""

from datetime import date
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from moneta_contracts.money import Minor

_CODE = (
    "^(bad_date|bad_amount|incomplete|unknown_scope|blank_row|not_cashback"
    "|not_imported|empty_cashback|rounded_amount|rounded_cashback|unread)$"
)
_FAULT = "^(layout_unrecognized|no_rows)$"


class LegacyAnomaly(BaseModel):
    """A skipped or noted legacy row. It holds codes and layout names, never cell text."""

    model_config = ConfigDict(extra="forbid")

    table: Annotated[str, Field(min_length=1, max_length=40)]
    row: Annotated[int, Field(ge=1)]
    code: Annotated[str, Field(pattern=_CODE)]
    column: Annotated[str, Field(max_length=40)] = ""


class LegacyFault(BaseModel):
    """A sheet that is present and could not be read."""

    model_config = ConfigDict(extra="forbid")

    table: Annotated[str, Field(min_length=1, max_length=40)]
    code: Annotated[str, Field(pattern=_FAULT)]
    column: Annotated[str, Field(max_length=40)] = ""


class LegacyContaRow(BaseModel):
    """One bank-ledger row, or one part of a split line."""

    model_config = ConfigDict(extra="forbid")

    description: Annotated[str, Field(min_length=1, max_length=500)]
    scope: Annotated[str, Field(min_length=1, max_length=80)]
    category: Annotated[str, Field(min_length=1, max_length=80)]
    detail: Annotated[str | None, Field(max_length=80)] = None
    booking_date: date
    value_date: date
    amount_minor: Minor
    row_no: Annotated[int, Field(ge=1)]


class LegacySpendRow(BaseModel):
    """One cash, card, or closed-card line. The value date places it in a month."""

    model_config = ConfigDict(extra="forbid")

    description: Annotated[str, Field(min_length=1, max_length=500)]
    amount_minor: Minor
    row_no: Annotated[int, Field(ge=1)]
    booking_date: date
    value_date: date
    category: Annotated[str | None, Field(max_length=80)] = None
    detail: Annotated[str | None, Field(max_length=80)] = None
    scope: Annotated[str, Field(min_length=1, max_length=80)] = "Conjunta"
    settlement_date: date | None = None


class LegacyCashbackRow(BaseModel):
    """One programme line from a cashback block."""

    model_config = ConfigDict(extra="forbid")

    row_no: Annotated[int, Field(ge=1)]
    booking_date: date
    description: Annotated[str, Field(min_length=1, max_length=500)]
    amount_minor: Minor
    cashback_minor: Minor
    programme: Annotated[str, Field(min_length=1, max_length=40)]


class LegacyAdjustment(BaseModel):
    """One labelled settlement adjustment."""

    model_config = ConfigDict(extra="forbid")

    row_no: Annotated[int, Field(ge=1)]
    label: Annotated[str, Field(min_length=1, max_length=80)]
    amount_minor: Minor
    booking_date: date | None = None


class LegacyWorkbook(BaseModel):
    """Every recognized table. Missing tables are empty."""

    model_config = ConfigDict(extra="forbid")

    conta: list[LegacyContaRow]
    levantamento: list[LegacySpendRow]
    cartao: list[LegacySpendRow]
    cashback: list[LegacyCashbackRow]
    adjustments: list[LegacyAdjustment]
    scopes: list[Annotated[str, Field(min_length=1, max_length=80)]]
    start_date: date | None = None
    anomalies: list[LegacyAnomaly]
    notes: list[LegacyAnomaly] = []
    faults: list[LegacyFault] = []
