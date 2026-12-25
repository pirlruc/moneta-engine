"""Templates, the account kind, aliases, and the ruleset version reach an import."""

from datetime import date
from uuid import uuid4

from fastapi.testclient import TestClient

from import_support import _clear, _household
from ledger_support import call
from pipeline_support import (
    Line,
    card_account,
    merchant,
    parts,
    post,
    proposal,
    staged,
)
from rule_lifecycle_support import _rule

_START = date(2024, 3, 1)


def test_a_split_rule_uses_its_template(account: tuple[TestClient, str]) -> None:
    """Templates: the parts of the named template divide the line."""
    shop = merchant()
    with _household(account) as (client, _name, account_id):
        template = post(client, "/api/v1/split-templates", _split_template())
        rule = _rule(f"regra {uuid4().hex[:8]}")
        rule["match"] = {"all": [{"field": "description", "op": "contains", "value": shop}]}
        rule["action"] = {"type": "split", "template_id": template["id"]}
        saved = post(client, "/api/v1/rules", rule)
        try:
            (row,) = staged(client, account_id, [Line(_START, f"COMPRA {shop}", -1000)])
            assert proposal(row)["source"] == "rule"
            assert [part["amount_minor"] for part in parts(row)] == [-100, -900]
        finally:
            call(client, "POST", f"/api/v1/rules/{saved['id']}:archive")


def test_the_account_kind_reaches_the_rules(account: tuple[TestClient, str]) -> None:
    """Account kind: a rule for card accounts matches a card line only."""
    shop = merchant()
    with _household(account) as (client, _name, account_id):
        card = card_account(client)
        rule = _rule(f"regra {uuid4().hex[:8]}")
        rule["match"] = {
            "all": [
                {"field": "description", "op": "contains", "value": shop},
                {"field": "account_kind", "op": "in", "value": ["credit_card"]},
            ]
        }
        saved = post(client, "/api/v1/rules", rule)
        try:
            (on_card,) = staged(client, card, [Line(_START, f"COMPRA {shop}", -1000)])
            (on_bank,) = staged(client, account_id, [Line(_START, f"COMPRA {shop}", -1000)])
            assert proposal(on_card)["source"] == "rule"
            assert proposal(on_bank)["source"] == "fallback"
        finally:
            call(client, "POST", f"/api/v1/rules/{saved['id']}:archive")
            _clear(card)


def _split_template() -> dict[str, object]:
    """A tenth and the remainder."""
    tenth = {"part": "percent", "bp": 1000, "scope_code": "joint", "category_code": "casa"}
    rest = {"part": "remainder", "scope_code": "joint", "category_code": "varias"}
    return {"name": f"modelo {uuid4().hex[:8]}", "parts": [tenth, rest]}
