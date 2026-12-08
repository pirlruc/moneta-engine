"""JSON bodies for a registered line. Source fields are not on the edit body."""

from datetime import date
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from moneta_contracts.api import AllocationDraft, Attestation
from moneta_contracts.enums import LinkType, TxnType
from moneta_contracts.money import CurrencyCode, Minor
from moneta_contracts.rules import Code


class NoteEdit(BaseModel):
    """The only field of a registered line a person may rewrite."""

    model_config = ConfigDict(extra="forbid")

    notes: Annotated[str | None, Field(max_length=2000)]


class AllocationReplace(BaseModel):
    """A full replacement of the parts of one line."""

    model_config = ConfigDict(extra="forbid")

    allocations: Annotated[list[AllocationDraft], Field(min_length=1, max_length=20)]
    attestation: Attestation | None = None


class BulkUpdate(BaseModel):
    """Labels applied to every part of each selected line. Amounts stay put."""

    model_config = ConfigDict(extra="forbid")

    ids: Annotated[list[UUID], Field(min_length=1, max_length=500)]
    scope_code: Code | None = None
    category_code: Code | None = None
    subcategory_code: Code | None = None
    tags: list[Code] | None = None
    attestation: Attestation | None = None

    @model_validator(mode="after")
    def has_a_change(self) -> Self:
        """Refuse a bulk edit that names no label.

        Returns:
            This body.

        Raises:
            ValueError: No label field was set.
        """
        chosen = (self.scope_code, self.category_code, self.subcategory_code, self.tags)
        if all(item is None for item in chosen):
            message = "choose a field"
            raise ValueError(message)
        return self


class LinkBody(BaseModel):
    """A manual link from this line to another registered line."""

    model_config = ConfigDict(extra="forbid")

    to_txn_id: UUID
    link_type: LinkType


class ManualEntry(BaseModel):
    """A cash line. Submitting the form is the confirmation."""

    model_config = ConfigDict(extra="forbid")

    account_id: UUID
    booking_date: date
    value_date: date
    description: Annotated[str, Field(min_length=1, max_length=500)]
    txn_type: TxnType
    amount_minor: Minor
    currency: CurrencyCode
    notes: Annotated[str | None, Field(max_length=2000)] = None
    allocations: Annotated[list[AllocationDraft], Field(min_length=1, max_length=20)]
