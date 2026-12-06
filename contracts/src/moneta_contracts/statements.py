"""Parser output. Amounts are minor units and the account hint is not stored."""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from moneta_contracts.money import CurrencyCode, Minor


class ParsedLine(BaseModel):
    """One source line, before categorization."""

    model_config = ConfigDict(extra="forbid")

    row_no: int = Field(ge=1)
    booking_date: date
    value_date: date
    description: str = Field(min_length=1, max_length=500)
    amount_minor: Minor
    currency: CurrencyCode
    original_amount_minor: Minor | None = None
    original_currency: CurrencyCode | None = None
    fx_rate: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=6)
    balance_after_minor: Minor | None = None
    external_ref: str | None = Field(default=None, max_length=120)


class CardStatementTotals(BaseModel):
    """Totals printed on a card statement."""

    model_config = ConfigDict(extra="forbid")

    previous_balance_minor: Minor
    purchases_minor: Minor
    payments_minor: Minor
    new_balance_minor: Minor
    amount_debited_minor: Minor
    cashback_reported_minor: Minor | None = None


class ParsedStatement(BaseModel):
    """The result of one parser run."""

    model_config = ConfigDict(extra="forbid")

    parser: str = Field(min_length=1, max_length=40)
    institution: str = Field(min_length=1, max_length=40)
    account_hint: str | None = Field(default=None, max_length=64)
    period_start: date | None = None
    period_end: date | None = None
    lines: list[ParsedLine]
    card_statement: CardStatementTotals | None = None


class CsvProfile(BaseModel):
    """A saved column mapping for a generic CSV export."""

    model_config = ConfigDict(extra="forbid")

    delimiter: str = Field(min_length=1, max_length=1)
    encoding: str = Field(pattern="^(utf-8|cp1252)$")
    skip_rows: int = Field(ge=0, le=50)
    header_row: bool
    columns: dict[str, str]
    date_format: str = Field(min_length=1, max_length=40)
    decimal_separator: str = Field(pattern="^[.,]$")
    thousands_separator: str = Field(pattern=r"^[ .]?$")
    amount_sign: str = Field(pattern="^(as_is|invert)$")
    default_currency: CurrencyCode

    @model_validator(mode="after")
    def columns_cover_a_line(self) -> "CsvProfile":
        """A mapping names the date and description, and one amount shape.

        Returns:
            This profile.

        Raises:
            ValueError: A column is unknown or the amount columns are incomplete.
        """
        names = set(self.columns)
        allowed = {
            "booking_date",
            "value_date",
            "description",
            "amount",
            "debit",
            "credit",
            "currency",
            "balance",
        }
        if not {"booking_date", "value_date", "description"} <= names:
            raise ValueError("map booking_date, value_date, and description")
        if "amount" not in names and not {"debit", "credit"} <= names:
            raise ValueError("map amount, or both debit and credit")
        if names - allowed:
            raise ValueError("unknown column")
        return self
