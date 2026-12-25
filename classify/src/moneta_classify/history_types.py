"""Confirmed lines the history matcher may copy. Nothing here is registered."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from moneta_contracts.api import AllocationDraft


@dataclass(frozen=True)
class PastPart:
    """One confirmed part of a past line."""

    scope_code: str
    category_code: str
    subcategory_code: str | None
    amount_minor: int


@dataclass(frozen=True)
class PastLine:
    """A confirmed line. Staged rows are not lines."""

    merchant_key: str
    sign: str
    value_date: date
    parts: tuple[PastPart, ...]
    line_id: str | None = None


@dataclass(frozen=True)
class HistoryQuery:
    """The line a proposal is being built for."""

    merchant_key: str
    sign: str
    amount_minor: int
    since: date
    exclude: str | None = None


@dataclass(frozen=True)
class HistoryHit:
    """A history proposal. Confirming it is a separate decision."""

    parts: tuple[AllocationDraft, ...]
    confidence: Decimal
    count: int = 0
    share: Decimal = Decimal("0")
