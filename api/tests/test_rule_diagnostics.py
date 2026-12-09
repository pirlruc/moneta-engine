"""Lint, suggestions, export, and merchant keys. Synthetic rows only."""

import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from auth_support import csrf, database
from import_support import _household, _object, drop_lines
from ledger_support import part
from moneta.jobs.diagnostics import run_lint
from moneta.jobs.merchants import recompute
from moneta.jobs.suggest import run_suggest
from moneta.jobs.worker import retrain_job
from moneta.models import Job, Rule, RuleStat
from reclassify_support import rule
from rule_lifecycle_support import _category

_WHEN = datetime(2026, 6, 1, 12, tzinfo=UTC)


def test_an_old_rule_is_linted(account: tuple[TestClient, str]) -> None:
    """A rule with no matches and several overrides is stored as findings."""
    with _household(account) as (client, _name, account_id):
        code, _category_id = _category(client)
        rule_id = rule(client, code, "joint", None)
        _age(rule_id)
        job = _job("lint_rules")
        with database() as db:
            retrain_job(db, job, _WHEN)
        sent = client.get("/api/v1/rules:lint", headers=csrf(client))
        assert sent.status_code == 200
        assert "never_matched" in sent.text
        assert "high_override" in sent.text
        assert rule_id in sent.text
        del account_id


def test_five_lines_become_a_suggestion(account: tuple[TestClient, str]) -> None:
    """Five confirmed lines that share a label become a draft, not a rule."""
    with _household(account) as (client, _name, _account_id):
        cash_id = _cash(client)
        merchant = _merchant()
        bought = _buy(client, cash_id, merchant)
        with database() as db:
            run_suggest(db, _WHEN)
        sent = client.get("/api/v1/rule-suggestions", headers=csrf(client))
        assert sent.status_code == 200
        assert merchant in sent.text
        suggestion_id = _id_of(sent.text, merchant)
        accepted = client.post(
            f"/api/v1/rule-suggestions/{suggestion_id}:accept",
            headers=csrf(client),
        )
        assert accepted.status_code == 200
        assert '"saved":false' in accepted.text.replace(" ", "")
        _forget(bought)


def test_a_suggestion_can_be_snoozed(account: tuple[TestClient, str]) -> None:
    """Snooze keeps the row open and records the date."""
    with _household(account) as (client, _name, _account_id):
        cash_id = _cash(client)
        merchant = _merchant()
        bought = _buy(client, cash_id, merchant)
        with database() as db:
            run_suggest(db, _WHEN)
        sent = client.get("/api/v1/rule-suggestions", headers=csrf(client))
        suggestion_id = _id_of(sent.text, merchant)
        dismissed = client.post(
            f"/api/v1/rule-suggestions/{suggestion_id}:dismiss",
            json={"snooze_days": 90},
            headers=csrf(client),
        )
        assert dismissed.status_code == 200
        assert '"status":"open"' in dismissed.text.replace(" ", "")
        _forget(bought)


def test_export_then_import_round_trips(account: tuple[TestClient, str]) -> None:
    """A renamed copy of an exported rule stores the same match."""
    with _household(account) as (client, _name, account_id):
        code, _category_id = _category(client)
        rule_id = rule(client, code, "joint", None)
        exported = client.get("/api/v1/rules:export", headers=csrf(client))
        assert exported.status_code == 200
        document, name = _copy(_object(exported.text), rule_id, client)
        applied = client.post(
            "/api/v1/rules:import",
            json={"mode": "apply", "on_name_conflict": "skip", "document": document},
            headers=csrf(client),
        )
        assert applied.status_code == 200, applied.text
        assert name in applied.text
        with database() as db:
            stored = db.scalars(select(Rule).where(Rule.name == name)).one()
            assert stored.origin == "imported"
            assert "LOJA TESTE" in json.dumps(stored.match)
        del account_id


def test_an_unknown_code_is_not_imported(account: tuple[TestClient, str]) -> None:
    """Apply writes nothing when a category code is unknown."""
    with _household(account) as (client, _name, _account_id):
        status, text = _import(client, "apply")
        assert status == 422, text
        preview, body = _import(client, "preview")
        assert preview == 200
        assert "rule_reference_invalid" in body


def test_an_alias_recomputes_the_key(account: tuple[TestClient, str]) -> None:
    """The derived key changes. The description does not."""
    with _household(account) as (client, _name, _account_id):
        cash_id = _cash(client)
        txn_id = _one(client, cash_id, "LOJA CASA")
        bought = [txn_id]
        current = client.get(f"/api/v1/transactions/{txn_id}", headers=csrf(client))
        key = str(_object(current.text)["merchant_key"])
        sent = client.post(
            "/api/v1/merchant-aliases",
            json={"pattern": key, "canonical": "Canon Teste", "is_regex": False},
            headers=csrf(client),
        )
        assert sent.status_code == 201, sent.text
        with database() as db:
            recompute(db)
        again = client.get(f"/api/v1/transactions/{txn_id}", headers=csrf(client))
        body = _object(again.text)
        assert body["merchant_key"] == "CANON TESTE"
        assert body["description"] == "COMPRA LOJA CASA"
        _forget(bought)


def test_a_missing_merchant_is_not_an_id(account: tuple[TestClient, str]) -> None:
    """The page helpers refuse a row that is not the one we asked for."""
    del account
    assert not _named(None, "x")
    assert not _named([1, {"name": "other"}], "x")
    with pytest.raises(AssertionError):
        _id_of('{"items": [1, {"merchant_key": "LOJA"}]}', "ABSENT")


def test_an_anonymous_lint_page_is_refused(account: tuple[TestClient, str]) -> None:
    """Listing findings requires a session."""
    client, _name = account
    assert client.get("/api/v1/rules:lint").status_code == 401


def _age(rule_id: str) -> None:
    """Backdate a rule and record five hits, two of them changed."""
    with database() as db:
        row = db.get(Rule, UUID(rule_id))
        assert row is not None
        row.created_at = datetime(2025, 1, 1, tzinfo=UTC)
        stat = db.get(RuleStat, row.id)
        assert stat is not None
        stat.hits_total = 5
        stat.overridden_total = 2
        run_lint(db, _WHEN)


def _job(kind: str) -> Job:
    """A job object. It is not inserted.

    Returns:
        The job.
    """
    payload: dict[str, object] = {"reason": "now"}
    return Job(
        run_after=_WHEN,
        max_attempts=3,
        attempts=0,
        status="queued",
        payload=payload,
        kind=kind,
    )


def _cash(client: TestClient) -> str:
    """A cash account.

    Returns:
        The id.
    """
    sent = client.post(
        "/api/v1/accounts",
        json={
            "name": f"Caixa {uuid4().hex[:8]}",
            "kind": "cash",
            "institution": "Home",
            "currency": "EUR",
        },
        headers=csrf(client),
    )
    assert sent.status_code == 201, sent.text
    return str(_object(sent.text)["id"])


def _merchant() -> str:
    """A letter-only merchant so a mixed token is not dropped.

    Returns:
        The key.
    """
    token = "".join(chr(ord("A") + int(char, 16)) for char in uuid4().hex[:8])
    return f"LOJA {token}"


def _buy(client: TestClient, account_id: str, merchant: str) -> list[str]:
    """Register five cash lines that share a merchant.

    Returns:
        The transaction ids.
    """
    return [_one(client, account_id, merchant, -1000 - amount) for amount in range(1, 6)]


def _forget(txn_ids: list[str]) -> None:
    """Remove the cash lines this test registered."""
    with database() as db:
        drop_lines(db, [UUID(txn_id) for txn_id in txn_ids])


def _one(client: TestClient, account_id: str, merchant: str, amount: int = -1000) -> str:
    """Register one cash line.

    Returns:
        The transaction id.
    """
    sent = client.post(
        "/api/v1/transactions",
        json={
            "account_id": account_id,
            "booking_date": "2026-05-02",
            "value_date": "2026-05-02",
            "description": f"COMPRA {merchant}",
            "amount_minor": amount,
            "currency": "EUR",
            "txn_type": "purchase",
            "allocations": [part(amount)],
        },
        headers=csrf(client),
    )
    assert sent.status_code == 201, sent.text
    return str(_object(sent.text)["id"])


def _id_of(text: str, merchant: str) -> str:
    """The suggestion id whose merchant is in the page.

    Returns:
        The id.
    """
    body = _object(text)
    raw = body.get("items")
    assert isinstance(raw, list)
    for item in raw:
        if isinstance(item, dict) and item.get("merchant_key") == merchant:
            return str(item["id"])
    message = merchant
    raise AssertionError(message)


def _copy(
    document: dict[str, object], rule_id: str, client: TestClient
) -> tuple[dict[str, object], str]:
    """Keep one rule and give it a new name.

    Returns:
        The document to import and the new name.
    """
    current = client.get(f"/api/v1/rules/{rule_id}", headers=csrf(client))
    name = str(_object(current.text)["name"])
    chosen = _named(document.get("rules"), name)
    renamed = f"regra {uuid4().hex[:8]}"
    chosen["name"] = renamed
    document["rules"] = [chosen]
    document["groups"] = []
    document["split_templates"] = []
    document["merchant_aliases"] = []
    return document, renamed


def _named(rules: object, name: str) -> dict[str, object]:
    """The exported rule with this name.

    Returns:
        A copy.
    """
    if not isinstance(rules, list):
        return {}
    for item in rules:
        if isinstance(item, dict) and item.get("name") == name:
            return dict(item)
    return {}


def _import(client: TestClient, mode: str) -> tuple[int, str]:
    """Import a rule that names an unknown category.

    Returns:
        The status and the body.
    """
    document = {
        "format": "moneta-rules",
        "schema_version": 1,
        "exported_at": "2026-06-01T00:00:00+00:00",
        "groups": [],
        "split_templates": [],
        "merchant_aliases": [],
        "rules": [
            {
                "name": f"regra {uuid4().hex[:8]}",
                "description": None,
                "group": None,
                "priority": None,
                "enabled": True,
                "match": {"all": [{"field": "merchant", "op": "equals", "value": "LOJA TESTE"}]},
                "action": {
                    "type": "classify",
                    "scope_code": "joint",
                    "category_code": "nope",
                    "tags": [],
                },
            }
        ],
    }
    sent = client.post(
        "/api/v1/rules:import",
        json={"mode": mode, "on_name_conflict": "skip", "document": document},
        headers=csrf(client),
    )
    return sent.status_code, sent.text
