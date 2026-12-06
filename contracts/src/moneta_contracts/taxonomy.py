"""Household and taxonomy drafts."""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from moneta_contracts.enums import AccountKind, BudgetClass, CategoryKind, MemberKind, ScopeKind
from moneta_contracts.labels import LocalizedLabel
from moneta_contracts.money import CurrencyCode
from moneta_contracts.rules import Code


class MemberDraft(BaseModel):
    """A household member."""

    model_config = ConfigDict(extra="forbid")

    display_name: Annotated[str, Field(min_length=1, max_length=80)]
    kind: MemberKind
    is_settlement_party: bool = False


class ScopeDraft(BaseModel):
    """A joint or personal scope."""

    model_config = ConfigDict(extra="forbid")

    code: Code
    label: LocalizedLabel
    kind: ScopeKind
    member_id: UUID | None = None

    @model_validator(mode="after")
    def member_matches_kind(self) -> "ScopeDraft":
        """A personal scope names one member. A joint scope does not.

        Returns:
            This scope.

        Raises:
            ValueError: The member does not match the scope kind.
        """
        personal = self.kind is ScopeKind.PERSONAL
        if personal and self.member_id is None:
            raise ValueError("a personal scope names a member")
        if not personal and self.member_id is not None:
            raise ValueError("a joint scope has no member")
        return self


class CategoryDraft(BaseModel):
    """A category. Only expenses have a budget class."""

    model_config = ConfigDict(extra="forbid")

    code: Code
    label: LocalizedLabel
    kind: CategoryKind
    budget_class: BudgetClass
    sort: Annotated[int, Field(ge=0, le=10_000)]

    @model_validator(mode="after")
    def budget_matches_kind(self) -> "CategoryDraft":
        """Expense categories are fixed or discretionary. Others are none.

        Returns:
            This category.

        Raises:
            ValueError: The budget class does not match the category kind.
        """
        expense = self.kind is CategoryKind.EXPENSE
        blank = self.budget_class is BudgetClass.NONE
        problem: str | None = None
        if expense and blank:
            problem = "an expense category needs a budget class"
        elif not expense and not blank:
            problem = "only an expense category has a budget class"
        if problem is not None:
            raise ValueError(problem)
        return self


class AccountDraft(BaseModel):
    """An account. The raw identifier is never part of this draft."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=80)]
    kind: AccountKind
    institution: Annotated[str, Field(min_length=1, max_length=40)]
    currency: CurrencyCode
    default_scope_code: Code | None = None
