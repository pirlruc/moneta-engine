"""Bilingual labels, and the scope and category a part can name."""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from moneta_contracts.rules import Code


class LocalizedLabel(BaseModel):
    """A taxonomy label in pt-PT and, when set, en."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    pt_pt: Annotated[str, Field(alias="pt-PT", min_length=1, max_length=80)]
    en: Annotated[str | None, Field(max_length=80)] = None

    @model_validator(mode="after")
    def english_is_not_blank(self) -> "LocalizedLabel":
        """An omitted English label falls back; a blank one is a mistake.

        Returns:
            This label.

        Raises:
            ValueError: English was present and blank.
        """
        if self.en is not None and not self.en.strip():
            raise ValueError("en must be omitted or non-empty")
        return self

    def text(self, locale: str) -> str:
        """Return the label for a locale, falling back to pt-PT.

        Returns:
            The Portuguese text, or English when `locale` is `en` and English is set.
        """
        if locale == "en" and self.en:
            return self.en
        return self.pt_pt


class CategoryTarget(BaseModel):
    """The scope and category a part proposes, without an amount."""

    model_config = ConfigDict(extra="forbid")

    scope_code: Code
    category_code: Code
    subcategory_code: Code | None = None
    beneficiary_id: UUID | None = None
    tags: Annotated[list[Code], Field(max_length=20)] = []
