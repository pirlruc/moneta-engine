"""The line a rule sees. Matching does not register it."""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class LineText:
    """Description and merchant, compared after folding."""

    description_norm: str
    merchant_key: str


@dataclass(frozen=True)
class LineAccount:
    """Account, its kind, and the normalized transaction type."""

    account_id: str
    account_kind: str
    txn_type: str


@dataclass(frozen=True)
class RuleLine:
    """Facts a condition can read. The amount keeps its sign."""

    text: LineText
    account: LineAccount
    sign: str
    amount_minor: int
    original_currency: str | None
    value_date: date
