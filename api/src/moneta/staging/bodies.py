"""Payloads for the review inbox. Confirming one of them registers a line."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from moneta_contracts.api import AllocationDraft, Attestation


class ProposalEdit(BaseModel):
    """A replacement proposal. The row stays in the inbox."""

    model_config = ConfigDict(extra="forbid")

    allocations: Annotated[list[AllocationDraft], Field(min_length=1, max_length=20)]


class ConfirmItem(BaseModel):
    """One selected row and the hash the person was shown."""

    model_config = ConfigDict(extra="forbid")

    row_id: UUID
    proposal_hash: Annotated[str, Field(min_length=64, max_length=64)]


class ConfirmBody(BaseModel):
    """The allocations the person saw, and the hash of that proposal.

    A row in a confirmation group also names every other pending member of the group.
    """

    model_config = ConfigDict(extra="forbid")

    allocations: Annotated[list[AllocationDraft], Field(min_length=1, max_length=20)]
    proposal_hash: Annotated[str, Field(min_length=64, max_length=64)]
    members: Annotated[list[ConfirmItem], Field(max_length=200)] | None = None


class BulkConfirm(BaseModel):
    """A page of rows and the per-scope summary the dialog showed."""

    model_config = ConfigDict(extra="forbid")

    items: Annotated[list[ConfirmItem], Field(min_length=1, max_length=200)]
    attestation: Attestation


class SkipBody(BaseModel):
    """Rows the person set aside, and why."""

    model_config = ConfigDict(extra="forbid")

    row_ids: Annotated[list[UUID], Field(min_length=1, max_length=200)]
    reason: Literal["duplicate", "not_ours", "other"]
