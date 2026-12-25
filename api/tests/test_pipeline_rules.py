"""Templates, the account kind, aliases, and the ruleset version reach an import."""

from datetime import date
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session as DbSession

from import_support import _clear, _household
from json_support import nested
from ledger_support import call
from moneta.jobs.merchants import recompute
from moneta.models import ImportRow, Setting
from moneta.rules import sources
from moneta_classify.rule_eval import SourceRule
from pipeline_support import (
    Line,
    card_account,
    merchant,
    parts,
    post,
    proposal,
    session,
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


def test_an_alias_names_the_merchant(account: tuple[TestClient, str]) -> None:
    """Aliases: the import uses them, and a later change reaches pending rows."""
    shop, known, renamed = merchant(), merchant(), merchant()
    with _household(account) as (client, _name, account_id):
        alias: dict[str, object] = {"pattern": f"{shop}*", "canonical": known}
        saved = post(client, "/api/v1/merchant-aliases", alias)
        try:
            (row,) = staged(client, account_id, [Line(_START, f"COMPRA {shop}", -100)])
            assert nested(row["parsed"])["merchant_key"] == _key(known)
            later: dict[str, object] = {"pattern": f"{shop}*", "canonical": renamed, "priority": 5}
            second = post(client, "/api/v1/merchant-aliases", later)
            with session() as db:
                recompute(db)
                db.commit()
                found = db.get_one(ImportRow, UUID(str(row["id"])))
                assert found.parsed["merchant_key"] == _key(renamed)
            call(client, "DELETE", f"/api/v1/merchant-aliases/{second['id']}")
        finally:
            call(client, "DELETE", f"/api/v1/merchant-aliases/{saved['id']}")


def test_older_rules_are_not_stamped_as_newer(
    account: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ruleset version is read before the rules are."""
    load = sources._sources
    seen: list[int] = []

    def bumped(db: DbSession) -> list[SourceRule]:
        found = load(db)
        with session() as other:
            row = other.get_one(Setting, "ruleset_version")
            seen.append(int(str(row.value)))
            row.value = seen[-1] + 1
            other.commit()
        return found

    with _household(account) as (client, _name, account_id):
        monkeypatch.setattr(sources, "_sources", bumped)
        (row,) = staged(client, account_id, [Line(_START, f"COMPRA {merchant()}", -100)])
        with session() as db:
            found = db.get_one(ImportRow, UUID(str(row["id"])))
            assert found.proposal_ruleset_version == seen[0]


def _key(name: str) -> str:
    """Return the merchant key of a name."""
    return " ".join(name.split()[:3])


def _split_template() -> dict[str, object]:
    """A tenth and the remainder."""
    tenth = {"part": "percent", "bp": 1000, "scope_code": "joint", "category_code": "casa"}
    rest = {"part": "remainder", "scope_code": "joint", "category_code": "varias"}
    return {"name": f"modelo {uuid4().hex[:8]}", "parts": [tenth, rest]}
