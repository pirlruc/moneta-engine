"""Figures reports return. Pending rows are counted and not included."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from moneta_contracts.money import Minor


class PendingFigure(BaseModel):
    """Staged lines whose value date falls in the requested period."""

    model_config = ConfigDict(extra="forbid")

    count: Annotated[int, Field(ge=0)]
    total_minor: Minor
