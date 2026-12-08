"""Bodies for trying a rule before it is saved. Nothing here is stored."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AdHoc(BaseModel):
    """A synthetic line. It is not a ledger row."""

    model_config = ConfigDict(extra="forbid")

    description: Annotated[str, Field(min_length=1, max_length=200)]
    amount_minor: int
    sign: Literal["debit", "credit"]
    account_id: UUID


class DraftBody(BaseModel):
    """An unsaved match and action."""

    model_config = ConfigDict(extra="forbid")

    match: dict[str, object]
    action: dict[str, object]


class TestBody(DraftBody):
    """A draft plus a window, or one synthetic line."""

    model_config = ConfigDict(extra="forbid")

    period: Literal["3m", "12m", "24m", "all"] | None = None
    account_ids: list[UUID] | None = None
    limit: Annotated[int, Field(ge=1, le=200)] = 50
    cursor: UUID | None = None
    ad_hoc: AdHoc | None = None
    priority: int | None = None
