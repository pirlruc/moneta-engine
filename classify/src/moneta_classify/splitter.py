"""Split a line into minor units. The result is a proposal, not a ledger row."""

from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction

from moneta_classify.splitter_math import largest_remainder
from moneta_contracts.api import AllocationDraft
from moneta_contracts.enums import AllocationSource
from moneta_contracts.errors import ContractInvalid, FieldError
from moneta_contracts.templates import (
    FixedPart,
    PercentPart,
    RatioPart,
    RemainderPart,
    TemplatePart,
    check_template,
)

_BP = 10_000


def allocate(total_minor: int, parts: Sequence[TemplatePart]) -> list[int]:
    """Split `total_minor` across template parts.

    Fixed parts take their own amount, with the line's sign. Percents and
    ratios share what remains by largest remainder. One remainder takes the rest.

    Returns:
        One signed amount per part. The amounts add up to `total_minor`.

    Raises:
        ContractInvalid: The parts cannot cover the line, or fixed parts are too large.
    """
    check_template(parts)
    magnitude = abs(total_minor)
    if _fixed(parts) > magnitude:
        message = "fixed parts are larger than the line"
        raise ContractInvalid([FieldError(pointer="/parts", code="fixed_exceeds", message=message)])
    unsigned = _unsigned(parts, magnitude - _fixed(parts))
    return [_signed(total_minor, amount) for amount in unsigned]


def apply_template(total_minor: int, parts: Sequence[TemplatePart]) -> list[AllocationDraft]:
    """Propose labelled parts for a line. Nothing is registered.

    Returns:
        Draft allocations whose source is `template`.
    """
    amounts = allocate(total_minor, parts)
    return [_draft(part, amount) for part, amount in zip(parts, amounts, strict=True)]


def _fixed(parts: Sequence[TemplatePart]) -> int:
    """Sum the fixed amounts.

    Returns:
        The total of the fixed parts, as a non-negative magnitude.
    """
    return sum(part.minor for part in parts if isinstance(part, FixedPart))


def _unsigned(parts: Sequence[TemplatePart], pool: int) -> list[int]:
    """Assign the magnitude that remains after fixed parts.

    Returns:
        One non-negative amount per part, including the fixed amounts.

    Raises:
        ContractInvalid: A gap remains and no remainder part can take it.
    """
    shares = _share_group(parts, pool)
    amounts, consumed, remainder_at = _place(parts, shares)
    if remainder_at is not None:
        amounts[remainder_at] = pool - consumed
        return amounts
    if consumed != pool:
        message = "the parts leave an amount with no remainder"
        raise ContractInvalid([FieldError(pointer="/parts", code="unallocated", message=message)])
    return amounts


@dataclass
class _Seat:
    """How far a placement has read the share list."""

    consumed: int = 0
    cursor: int = 0
    remainder_at: int | None = None


def _place(
    parts: Sequence[TemplatePart],
    shares: Sequence[int],
) -> tuple[list[int], int, int | None]:
    """Lay fixed amounts and shares into part order.

    Returns:
        The amounts so far, how much of the pool the shares took, and the remainder index.
    """
    seat = _Seat()
    amounts = [_cell(part, index, shares, seat) for index, part in enumerate(parts)]
    return amounts, seat.consumed, seat.remainder_at


def _cell(part: TemplatePart, index: int, shares: Sequence[int], seat: _Seat) -> int:
    """Place one part and advance the share cursor.

    Returns:
        The amount for this part.
    """
    if isinstance(part, FixedPart):
        return part.minor
    if isinstance(part, RemainderPart):
        seat.remainder_at = index
        return 0
    amount = shares[seat.cursor]
    seat.consumed += amount
    seat.cursor += 1
    return amount


def _share_group(parts: Sequence[TemplatePart], pool: int) -> list[int]:
    """Split the pool across percent parts, or across ratio parts.

    Returns:
        One amount per percent or ratio part, in part order.
    """
    percents = _bps(parts)
    if percents:
        quotas = [Fraction(pool * bp, _BP) for bp in percents]
        return largest_remainder(quotas)
    weights = _weights(parts)
    if not weights:
        return []
    return largest_remainder(_weight_quotas(pool, weights))


def _bps(parts: Sequence[TemplatePart]) -> list[int]:
    """Return the basis points of the percent parts.

    Returns:
        The basis points, in part order.
    """
    return [part.bp for part in parts if isinstance(part, PercentPart)]


def _weights(parts: Sequence[TemplatePart]) -> list[int]:
    """Return the weights of the ratio parts.

    Returns:
        The weights, in part order.
    """
    return [part.weight for part in parts if isinstance(part, RatioPart)]


def _weight_quotas(pool: int, weights: Sequence[int]) -> list[Fraction]:
    """Turn weights into exact shares of the pool.

    Returns:
        One quota per weight.
    """
    whole = sum(weights)
    return [Fraction(pool * weight, whole) for weight in weights]


def _signed(total: int, amount: int) -> int:
    """Give a magnitude the line's sign.

    Returns:
        `amount`, or its negation when the line is negative.
    """
    if total < 0:
        return -amount
    return amount


def _draft(part: TemplatePart, amount: int) -> AllocationDraft:
    """Build one proposal from a template part.

    Returns:
        The draft. It is not a registered allocation.
    """
    return AllocationDraft(
        amount_minor=amount,
        scope_code=part.scope_code,
        category_code=part.category_code,
        subcategory_code=part.subcategory_code,
        beneficiary_id=part.beneficiary_id,
        tags=list(part.tags),
        source=AllocationSource.TEMPLATE,
    )
