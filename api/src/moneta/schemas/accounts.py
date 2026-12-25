"""Answers of the account routes."""

from moneta.schemas.base import Page, View


class AccountView(View):
    """An account, without its identifier."""

    id: str
    name: str
    kind: str
    institution: str
    currency: str
    default_scope_id: str | None


class AccountPage(Page[AccountView]):
    """One page of accounts."""
