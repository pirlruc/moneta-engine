"""Bodies for a reclassify preview and its apply. Nothing here is written."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from moneta_contracts.api import Attestation


class Window(BaseModel):
    """The registered lines a preview may consider."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    start: Annotated[date, Field(alias="from")]
    end: Annotated[date, Field(alias="to")]
    account_ids: list[UUID] | None = None
    include_manual: bool = False


class RunBody(BaseModel):
    """A request to preview rule changes on registered lines."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["rule", "ruleset"]
    rule_id: UUID | None = None
    filter: Window


class ApplyBody(BaseModel):
    """Which previewed lines a person accepted."""

    model_config = ConfigDict(extra="forbid")

    accept_label_changes: bool = False
    accepted_scope_change_ids: list[UUID] | None = None
    attestation: Attestation | None = None
