"""Answers of the member routes."""

from moneta.schemas.base import Page, View


class MemberView(View):
    """A household member. `kind` is `adult` or `child` today."""

    id: str
    display_name: str
    kind: str
    is_settlement_party: bool
    active: bool


class MemberPage(Page[MemberView]):
    """One page of members."""
