"""Actions a rule may propose. They never confirm a line."""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from moneta_contracts.rule_limits import Code


class ClassifyAction(BaseModel):
    """Set the scope and category a matching line is proposed as."""

    model_config = ConfigDict(extra="forbid")

    type: Annotated[str, Field(pattern="^classify$")]
    scope_code: Code | None = None
    category_code: Code
    subcategory_code: Code | None = None
    beneficiary_id: UUID | None = None
    tags: Annotated[list[Code], Field(max_length=20)] = []


class SplitAction(BaseModel):
    """Apply a saved split template."""

    model_config = ConfigDict(extra="forbid")

    type: Annotated[str, Field(pattern="^split$")]
    template_id: UUID


class TagAction(BaseModel):
    """Add tags without deciding the category."""

    model_config = ConfigDict(extra="forbid")

    type: Annotated[str, Field(pattern="^tag$")]
    tags: Annotated[list[Code], Field(min_length=1, max_length=20)]
