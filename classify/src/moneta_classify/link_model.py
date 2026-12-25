"""Proposal shapes for links. None of these rows are registered."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum

from moneta_contracts.api import AllocationDraft
from moneta_contracts.enums import CategoryKind, ConfidenceBand, LinkType, TxnType


class Reconciliation(StrEnum):
    """How a card debit sits against a statement."""

    RECONCILED = "reconciled"
    AMOUNT_MISMATCH = "amount_mismatch"
    MISSING_STATEMENT = "missing_statement"


@dataclass(frozen=True)
class LineKey:
    """The account and merchant a matcher compares."""

    account_id: str
    merchant_key: str


@dataclass(frozen=True)
class FxTrace:
    """Why a purchase can host a conversion fee."""

    original_currency: str | None = None
    prior_fx: bool = False


@dataclass(frozen=True)
class LinkLine:
    """One synthetic or staged line the linker may read."""

    line_id: str
    key: LineKey
    value_date: date
    description_norm: str
    txn_type: TxnType
    amount_minor: int
    fx: FxTrace = field(default_factory=FxTrace)


@dataclass(frozen=True)
class ParentPart:
    """A confirmed allocation the child may inherit by ratio."""

    scope_code: str
    category_code: str
    amount_minor: int
    confidence: Decimal
    subcategory_code: str | None = None


@dataclass(frozen=True)
class StatementView:
    """The statement figures a settlement proposal needs.

    `merchant_key` is the debit name of the card account. A statement without one can
    explain the debit of any card.
    """

    statement_id: str
    amount_debited_minor: int
    due_date: date
    merchant_key: str | None = None


@dataclass(frozen=True)
class InheritedAllocation:
    """A draft copied from a parent. It is not a ledger row."""

    draft: AllocationDraft
    confidence: Decimal


@dataclass(frozen=True)
class ProposedLink:
    """A fee, refund, or similar tie. Nothing is written."""

    from_id: str
    to_id: str
    link_type: LinkType
    parts: tuple[InheritedAllocation, ...]


@dataclass(frozen=True)
class RefundProposal:
    """A refund link, or a request that history propose the category."""

    link: ProposedLink | None
    needs_history: bool
    confidence_cap: ConfidenceBand | None


@dataclass(frozen=True)
class SettlementProposal:
    """A card-debit proposal. The category is settlement, not an expense."""

    line_id: str
    statement_id: str | None
    status: Reconciliation
    difference_minor: int | None
    category_code: str
    category_kind: CategoryKind


@dataclass(frozen=True)
class WithdrawalProposal:
    """A cash mirror to create only when a person confirms the withdrawal."""

    line_id: str
    category_code: str
    category_kind: CategoryKind
    mirror_amount_minor: int
    link_type: LinkType
