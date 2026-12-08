"""JSON bodies for a saved split. A preview does not register a line."""

from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from moneta_contracts.money import Minor
from moneta_contracts.templates import TemplatePart


class TemplateBody(BaseModel):
    """A named split. The parts are checked before they are stored."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=80)]
    parts: Annotated[list[TemplatePart], Field(min_length=1, max_length=20)]


class TemplatePatch(BaseModel):
    """A rename, a new part list, or both."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=80)] | None = None
    parts: Annotated[list[TemplatePart], Field(min_length=1, max_length=20)] | None = None

    @model_validator(mode="after")
    def names_a_field(self) -> Self:
        """Refuse a patch that changes nothing.

        Returns:
            This body.

        Raises:
            ValueError: Neither the name nor the parts were sent.
        """
        if self.name is None and self.parts is None:
            message = "name a field"
            raise ValueError(message)
        return self


class PreviewBody(BaseModel):
    """An amount and either a saved template or a part list."""

    model_config = ConfigDict(extra="forbid")

    amount_minor: Minor
    template_id: UUID | None = None
    parts: Annotated[list[TemplatePart], Field(min_length=1, max_length=20)] | None = None

    @model_validator(mode="after")
    def one_source(self) -> Self:
        """A preview names a saved template or sends its parts.

        Returns:
            This body.

        Raises:
            ValueError: Both sources were sent, or neither was.
        """
        has_id = self.template_id is not None
        has_parts = self.parts is not None
        if has_id == has_parts:
            message = "name a template or its parts"
            raise ValueError(message)
        return self
