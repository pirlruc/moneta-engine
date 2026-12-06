"""Payloads shared by confirmation, problems, and pages."""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from moneta_contracts.enums import AllocationSource
from moneta_contracts.errors import ContractInvalid, FieldError
from moneta_contracts.labels import CategoryTarget
from moneta_contracts.money import Minor, same_sign


class AllocationDraft(CategoryTarget):
    """One labelled part of a line. The parts of a line sum to its amount."""

    amount_minor: Minor
    note: Annotated[str | None, Field(max_length=200)] = None
    source: AllocationSource


class ScopeAttestation(BaseModel):
    """How many selected lines, and their total, fall in one scope."""

    model_config = ConfigDict(extra="forbid")

    scope_id: UUID
    count: Annotated[int, Field(ge=0)]
    total_minor: Minor


class Attestation(BaseModel):
    """The summary a person confirmed before a bulk change."""

    model_config = ConfigDict(extra="forbid")

    by_scope: list[ScopeAttestation]
    total_count: Annotated[int, Field(ge=0)]
    total_minor: Minor


class Problem(BaseModel):
    """RFC 9457 problem details plus a stable `code`."""

    model_config = ConfigDict(extra="forbid")

    type: str = "about:blank"
    title: str
    status: Annotated[int, Field(ge=400, le=599)]
    code: str
    errors: list[FieldError] = []


def check_allocations(total: int, parts: list[AllocationDraft]) -> None:
    """Require a non-empty split whose parts match `total` in sum and sign.

    Raises:
        ContractInvalid: The parts are empty, mixed in sign, or do not sum to the total.
    """
    errors: list[FieldError] = []
    if not parts:
        errors.append(
            FieldError(pointer="/allocations", code="empty", message="a line needs a part")
        )
    for index, part in enumerate(parts):
        if not same_sign(total, part.amount_minor):
            errors.append(
                FieldError(
                    pointer=f"/allocations/{index}/amount_minor",
                    code="sign",
                    message="a part is zero or has the line's sign",
                )
            )
    if parts and sum(part.amount_minor for part in parts) != total:
        errors.append(
            FieldError(
                pointer="/allocations",
                code="allocation_sum_mismatch",
                message="the parts do not add up to the line",
            )
        )
    if errors:
        raise ContractInvalid(errors)


def _row_key(row: ScopeAttestation) -> tuple[UUID, int, int]:
    """Order one scope row so two attestations compare independent of order.

    Returns:
        Scope id, count, and total.
    """
    return (row.scope_id, row.count, row.total_minor)


def attestations_match(left: Attestation, right: Attestation) -> bool:
    """Compare two summaries by scope, count, and total.

    Returns:
        Whether the attestations describe the same confirmation.
    """
    if left.total_count != right.total_count or left.total_minor != right.total_minor:
        return False
    return sorted(left.by_scope, key=_row_key) == sorted(right.by_scope, key=_row_key)


class Page[T](BaseModel):
    """One cursor page. `next_cursor` is null on the last page."""

    model_config = ConfigDict(extra="forbid")

    items: list[T]
    next_cursor: str | None = None
