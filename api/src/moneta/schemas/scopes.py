"""Answers of the scope routes."""

from moneta.schemas.base import Page, View


class ScopeView(View):
    """A scope. `label` maps a locale to its text."""

    id: str
    code: str
    label: dict[str, str]
    kind: str
    member_id: str | None


class ScopePage(Page[ScopeView]):
    """One page of scopes."""


class ShareView(View):
    """One member's share of a joint scope from one date, in basis points."""

    member_id: str
    share_bp: int
    valid_from: str


class SharesResult(View):
    """The shares that were stored."""

    shares: list[ShareView]
