"""Portable ruleset branches. Synthetic names only. Nothing here registers a file line."""

from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from auth_support import csrf, database
from import_support import _household, _object, drop_lines
from ledger_support import call, part
from moneta.jobs.diagnostics import queue_lint, run_lint
from moneta.jobs.merchants import recompute
from moneta.jobs.suggest import run_suggest
from moneta.jobs.worker import retrain_job
from moneta.models import Account, Category, Subcategory
from rule_lifecycle_support import _category
from test_rule_diagnostics import _WHEN, _cash, _job, _merchant

_ACTION = {"type": "classify", "scope_code": "joint", "category_code": "varias", "tags": []}


def test_apply_replace_and_rename(account: tuple[TestClient, str]) -> None:
    """A document creates rows, then replaces them, then stores renamed copies."""
    with _household(account) as (client, _name, account_id):
        title = f"grupo {uuid4().hex[:8]}"
        status, text = _send(client, "apply", "skip", _bundle(client, account_id, title))
        assert status == 200, text
        status, text = _send(client, "apply", "replace", _bundle(client, account_id, title))
        assert status == 200, text
        status, text = _send(client, "apply", "rename", _bundle(client, account_id, title))
        assert status == 200, text
        status, text = _send(client, "apply", "skip", _bundle(client, account_id, title))
        assert status == 200, text
        status, text = _send(client, "apply", "skip", _linked(title))
        assert status == 200, text
        exported = client.get("/api/v1/rules:export", headers=csrf(client))
        assert title in exported.text


def test_a_preview_reports_each_problem(account: tuple[TestClient, str]) -> None:
    """Preview writes nothing and names the bad pattern, group, and parts."""
    with _household(account) as (client, _name, account_id):
        status, text = _send(client, "preview", "rename", _broken(client, account_id))
        assert status == 200, text
        assert "invalid_regex" in text
        assert "rule_reference_invalid" in text
        assert "rule_invalid" in text


def test_lint_and_suggestion_edges(account: tuple[TestClient, str]) -> None:
    """A manual lint, a bad cursor, a closed suggestion, and a second pass."""
    with _household(account) as (client, _name, _account_id):
        queued = client.post("/api/v1/rules:lint", headers=csrf(client))
        assert queued.status_code == 202, queued.text
        refused = client.get("/api/v1/rules:lint", params={"cursor": "nope"})
        assert refused.status_code == 422
        followed = client.get(
            "/api/v1/rules:lint",
            params={"cursor": str(uuid4())},
            headers=csrf(client),
        )
        assert followed.status_code == 200
        missing = client.post(f"/api/v1/rule-suggestions/{uuid4()}:accept", headers=csrf(client))
        assert missing.status_code == 404
        closed = client.post(
            f"/api/v1/rule-suggestions/{uuid4()}:dismiss",
            json={},
            headers=csrf(client),
        )
        assert closed.status_code == 404
        _second_pass(client)


def test_an_anonymous_import_is_refused(account: tuple[TestClient, str]) -> None:
    """Import requires a session."""
    client, _name = account
    sent = client.post(
        "/api/v1/rules:import",
        json={"mode": "preview", "on_name_conflict": "skip", "document": _empty()},
    )
    assert sent.status_code == 401


def _second_pass(client: TestClient) -> None:
    """Snooze a suggestion, archive a code, and recompute a key that is already current."""
    code, category_id = _category(client)
    sub = _subcategory(client, category_id)
    cash_id = _cash(client)
    bought = _lines(client, cash_id, code, sub)
    try:
        _passes(client, category_id, sub)
    finally:
        _forget(bought)


def _bundle(client: TestClient, account_id: str, title: str) -> dict[str, object]:
    """One group, one template, one alias, and a rule that names the account.

    Returns:
        The document.
    """
    label = _account_name(client, account_id)
    account_leaf: dict[str, object] = {"field": "account", "op": "in", "value": [label]}
    merchant_leaf: dict[str, object] = {"field": "merchant", "op": "equals", "value": "LOJA TESTE"}
    match: dict[str, object] = {"all": [account_leaf, {"not": merchant_leaf}]}
    return _document(
        [{"name": title, "description": "pasta", "sort": 1, "enabled": True}],
        [_rule(title, match, f"regra {title}")],
        [_template(title)],
        [_alias(title)],
    )


def _linked(title: str) -> dict[str, object]:
    """A rule in a group this document does not define.

    Returns:
        The document. The group already exists.
    """
    leaf: dict[str, object] = {"field": "merchant", "op": "equals", "value": "LOJA TESTE"}
    match: dict[str, object] = {"all": [leaf]}
    other = f"grupo {uuid4().hex[:8]}"
    return _document([_folder(other)], [_rule(title, match)], [], [])


def _broken(client: TestClient, account_id: str) -> dict[str, object]:
    """Rows that exercise the refusal branches.

    Returns:
        The document.
    """
    label = _account_name(client, account_id)
    shared = f"grupo {uuid4().hex[:8]}"
    long = "g" * 119
    groups = [_folder(shared), _folder(shared), _folder(shared), _folder(long), _folder(long)]
    rules = [
        _rule(None, {"field": "account", "op": "in", "value": "ghost"}),
        _rule(None, {"field": "account", "op": "in", "value": [label, "ghost"]}),
        _rule(None, {"field": "account", "op": "in", "value": [str(uuid4())]}),
        _rule(None, {"field": "account", "op": "in", "value": [1]}),
        _rule(None, {"field": "account", "op": "in", "value": 1}),
        _rule(None, {"not": "x"}),
        _rule(None, {"not": {"field": "account", "op": "in", "value": ["ghost"]}}),
        _rule(None, {"all": [{"field": "account", "op": "in", "value": ["ghost"]}]}),
        _rule("ausente", {"all": [{"field": "merchant", "op": "equals", "value": "LOJA TESTE"}]}),
        _rule(None, {"all": [{"field": "merchant", "op": "regex", "value": "("}]}),
    ]
    templates = [_bad_template(), _unknown_template()]
    aliases = [
        {"pattern": "(", "is_regex": True, "canonical": "Canon Teste", "priority": 0},
        {"pattern": "LOJA", "is_regex": True, "canonical": "Canon Teste", "priority": 0},
    ]
    return _document(groups, rules, templates, aliases)


def _send(
    client: TestClient, mode: str, conflict: str, document: dict[str, object]
) -> tuple[int, str]:
    """Post one import.

    Returns:
        The status and the body.
    """
    return call(
        client,
        "POST",
        "/api/v1/rules:import",
        {"mode": mode, "on_name_conflict": conflict, "document": document},
    )


def _document(
    groups: list[dict[str, object]],
    rules: list[dict[str, object]],
    templates: list[dict[str, object]],
    aliases: list[dict[str, object]],
) -> dict[str, object]:
    """A portable document.

    Returns:
        The JSON body.
    """
    return {
        "format": "moneta-rules",
        "schema_version": 1,
        "exported_at": "2026-06-01T00:00:00+00:00",
        "groups": groups,
        "rules": rules,
        "split_templates": templates,
        "merchant_aliases": aliases,
    }


def _rule(
    group: str | None, match: dict[str, object], name: str | None = None
) -> dict[str, object]:
    """One classify rule.

    Returns:
        The portable rule.
    """
    return {
        "name": name or f"regra {uuid4().hex[:8]}",
        "description": None,
        "group": group,
        "priority": None,
        "enabled": True,
        "match": match,
        "action": _ACTION,
    }


def _folder(name: str) -> dict[str, object]:
    """One group row.

    Returns:
        The portable group.
    """
    return {"name": name, "description": None, "sort": 0, "enabled": True}


def _unknown_template() -> dict[str, object]:
    """A template whose category code is not in the taxonomy.

    Returns:
        The portable template.
    """
    part_body = {"part": "remainder", "scope_code": "joint", "category_code": "nope", "tags": []}
    body: dict[str, object] = {"name": f"modelo {uuid4().hex[:8]}", "parts": [part_body]}
    return body


def _bad_template() -> dict[str, object]:
    """A template whose parts do not parse.

    Returns:
        The portable template.
    """
    body: dict[str, object] = {"name": f"modelo {uuid4().hex[:8]}", "parts": [{"part": "nope"}]}
    return body


def _template(title: str) -> dict[str, object]:
    """A remainder split.

    Returns:
        The portable template.
    """
    part_body = {"part": "remainder", "scope_code": "joint", "category_code": "varias", "tags": []}
    return {"name": f"modelo {title}", "parts": [part_body]}


def _alias(title: str) -> dict[str, object]:
    """An exact alias. The pattern is the title, not a glob.

    Returns:
        The portable alias.
    """
    return {"pattern": title.upper(), "is_regex": False, "canonical": "Canon Teste", "priority": 1}


def _account_name(_client: TestClient, account_id: str) -> str:
    """The display name.

    Returns:
        The name.
    """
    with database() as db:
        row = db.get(Account, UUID(account_id))
        assert row is not None
        return row.name


def _subcategory(client: TestClient, category_id: str) -> str:
    """A detail under the category.

    Returns:
        The code.
    """
    code = f"s{uuid4().hex[:8]}"
    sent = client.post(
        f"/api/v1/categories/{category_id}/subcategories",
        json={"code": code, "label": {"pt-PT": "Nota", "en": "Note"}},
        headers=csrf(client),
    )
    assert sent.status_code == 201, sent.text
    return code


def _empty() -> dict[str, object]:
    """A document with no rows.

    Returns:
        The JSON body.
    """
    return _document([], [], [], [])


def _lines(client: TestClient, account_id: str, category: str, sub: str) -> list[str]:
    """Five cash lines that share a merchant and a subcategory.

    Returns:
        The ids.
    """
    merchant = _merchant()
    found = []
    for amount in range(1, 6):
        body = part(-1000 - amount)
        body["category_code"] = category
        body["subcategory_code"] = sub
        sent = client.post(
            "/api/v1/transactions",
            headers=csrf(client),
            json={
                "description": f"COMPRA {merchant}",
                "account_id": account_id,
                "booking_date": "2026-05-02",
                "value_date": "2026-05-02",
                "amount_minor": -1000 - amount,
                "currency": "EUR",
                "txn_type": "purchase",
                "allocations": [body],
            },
        )
        assert sent.status_code == 201, sent.text
        found.append(str(_object(sent.text)["id"]))
    return found


def _passes(client: TestClient, category_id: str, sub: str) -> None:
    """Lint the archived codes, dismiss the suggestion, and recompute twice."""
    with database() as db:
        _archive(db, category_id, sub)
        run_suggest(db, _WHEN)
        run_suggest(db, _WHEN)
        queue_lint(db, _WHEN)
        queue_lint(db, _WHEN)
        run_lint(db, _WHEN)
    page = client.get("/api/v1/rule-suggestions", params={"limit": "1"}, headers=csrf(client))
    followed = client.get(
        "/api/v1/rule-suggestions",
        params={"cursor": str(uuid4())},
        headers=csrf(client),
    )
    assert followed.status_code == 200
    suggestion_id = _first(page.text)
    closed = client.post(
        f"/api/v1/rule-suggestions/{suggestion_id}:dismiss",
        json={},
        headers=csrf(client),
    )
    assert closed.status_code == 200, closed.text
    repeated = client.post(
        f"/api/v1/rule-suggestions/{suggestion_id}:dismiss",
        json={},
        headers=csrf(client),
    )
    assert repeated.status_code == 409
    again = client.post(
        f"/api/v1/rule-suggestions/{suggestion_id}:accept",
        headers=csrf(client),
    )
    assert again.status_code == 409
    with database() as db:
        run_suggest(db, _WHEN)
        recompute(db, _WHEN)
        retrain_job(db, _job("recompute_merchant_keys"), _WHEN)


def _archive(db: DbSession, category_id: str, sub: str) -> None:
    """Turn the category and the subcategory off so lint records them."""
    category = db.get(Category, UUID(category_id))
    assert category is not None
    category.active = False
    child = db.scalars(select(Subcategory).where(Subcategory.code == sub)).one()
    child.active = False


def _first(text: str) -> str:
    """The first suggestion id.

    Returns:
        The id.
    """
    body = _object(text)
    raw = body.get("items")
    assert isinstance(raw, list)
    item = raw[0]
    assert isinstance(item, dict)
    return str(item["id"])


def _forget(txn_ids: list[str]) -> None:
    """Remove the cash lines."""
    with database() as db:
        drop_lines(db, [UUID(txn_id) for txn_id in txn_ids])
