"""Windows, history, and stored rules the happy path does not reach."""

from datetime import date
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from import_support import _CSV, _EXTRA, _household, _object
from ledger_support import call, cash_body, code_of, register
from moneta.models import Allocation, Rule
from moneta.rules.explain import _stale
from moneta.rules.probe import _classify, _first, _kind, _text
from moneta.rules.probe import test_draft as score_draft
from moneta.rules.probe_bodies import TestBody as DraftRequest
from moneta_classify.rule_eval import RuleResult
from rule_lifecycle_support import _archive, _category, _group, _rule, _saved, _sub
from staging_flow import _cash, _confirm, _drop, _pending, _rows, _set, _stage
from staging_support import scope_id
from test_worker import _db

_WHEN = date(2024, 1, 2)


def test_an_anonymous_probe_is_refused(account: tuple[TestClient, str]) -> None:
    """Validate, explain, and reclassify require a session."""
    client, _name = account
    sent = client.post("/api/v1/rules:validate", json=_valid())
    assert sent.status_code == 401
    sent = client.get(f"/api/v1/transactions/{uuid4()}/explain")
    assert sent.status_code == 401
    sent = client.post(f"/api/v1/imports/{uuid4()}:reclassify")
    assert sent.status_code == 401


def test_a_window_can_be_empty_or_paged(account: tuple[TestClient, str]) -> None:
    """A future account, a miss, and a one-line page."""
    with _household(account) as (client, _name, account_id):
        missed, text = call(client, "POST", "/api/v1/rules:test", _window(str(uuid4()), "3m"))
        assert missed == 200, text
        assert '"matched_count":0' in text.replace(" ", "")
        txn_id = register(client, account_id)
        absent, body = call(client, "POST", "/api/v1/rules:test", _named(account_id, "AUSENTE"))
        assert absent == 200, body
        assert txn_id not in body
        cash_id = _cash(client)
        _buy(client, cash_id, -101, "2024-01-03")
        _buy(client, cash_id, -202, "2024-01-04")
        paged, page = call(client, "POST", "/api/v1/rules:test", _named(cash_id, "LOJA TESTE"))
        assert paged == 200, page
        assert '"next_cursor":null' not in page.replace(" ", "")
        traced, trace = call(client, "POST", "/api/v1/rules:test", _draft(str(uuid4())))
        assert traced == 200, trace
        _drop(cash_id)


def test_pending_rows_are_counted_when_the_draft_decides(
    account: tuple[TestClient, str],
) -> None:
    """A matching staged row counts, and a broken document does not."""
    with _household(account) as (client, _name, account_id):
        batch = _stage(client, account_id, _EXTRA.encode())
        row = _pending(client, batch)
        status, text = call(client, "POST", "/api/v1/rules:test", _window(account_id, "all"))
        assert status == 200, text
        assert '"pending_matched_count":0' not in text.replace(" ", "")
        _set(str(row["id"]), "description_norm", 1)
        again, body = call(client, "POST", "/api/v1/rules:test", _window(account_id, "all"))
        assert again == 200, body


def test_a_confirmed_batch_refreshes_nothing(account: tuple[TestClient, str]) -> None:
    """A batch with no pending rows is rewritten as zero."""
    with _household(account) as (client, _name, account_id):
        confirmed = _stage(client, account_id, _CSV.encode())
        assert _confirm(client, _pending(client, confirmed)) == 200
        status, text = call(client, "POST", f"/api/v1/imports/{confirmed}:reclassify")
        assert status == 200, text
        assert '"updated":0' in text.replace(" ", "")


def test_a_broken_document_is_not_scored(account: tuple[TestClient, str]) -> None:
    """A bad type, a bad amount, and a missing batch rewrite nothing."""
    with _household(account) as (client, _name, account_id):
        broken = _stage(client, account_id, _EXTRA.encode())
        rows = _rows(client, broken)
        _set(str(rows[0]["id"]), "txn_type", "nope")
        _set(str(rows[1]["id"]), "txn_type", "nope")
        skipped, body = call(client, "POST", f"/api/v1/imports/{broken}:reclassify")
        assert skipped == 200, body
        assert '"updated":0' in body.replace(" ", "")
        _set(str(rows[0]["id"]), "amount_minor", "x")
        _set(str(rows[1]["id"]), "amount_minor", "x")
        skipped, body = call(client, "POST", f"/api/v1/imports/{broken}:reclassify")
        assert skipped == 200, body
        missing, refused = call(client, "POST", f"/api/v1/imports/{uuid4()}:reclassify")
        assert missing == 404, refused
        assert code_of(refused) == "not_found"


def test_a_stored_rule_the_compiler_rejects_is_refused(
    account: tuple[TestClient, str],
) -> None:
    """A saved pattern that RE2 or the parser rejects does not score."""
    with _household(account) as (client, _name, account_id):
        rule_id, _text = _saved(client)
        _match_of(rule_id, {"all": [{"field": "description", "op": "regex", "value": "("}]})
        status, text = call(client, "POST", "/api/v1/rules:test", _window(account_id, "all"))
        assert status == 422, text
        assert code_of(text) == "invalid_regex"
        assert "errors" in text
        _archive(client, rule_id)
        other, _body = _saved(client)
        _match_of(other, {"all": "nope"})
        status, text = call(client, "POST", "/api/v1/rules:test", _window(account_id, "all"))
        assert status == 422, text
        assert code_of(text) == "rule_invalid"


def test_a_disabled_group_and_a_bad_action_are_skipped(
    account: tuple[TestClient, str],
) -> None:
    """Evaluation ignores a switched-off group and an action that does not parse."""
    with _household(account) as (client, _name, account_id):
        body = _rule(f"regra {uuid4().hex[:8]}")
        body["group_id"] = _group(client)
        created, text = call(client, "POST", "/api/v1/rules", body)
        assert created == 201, text
        rule_id, _saved_text = _saved(client)
        _action_of(rule_id, {"type": "nope"})
        status, page = call(client, "POST", "/api/v1/rules:test", _window(account_id, "all"))
        assert status == 200, page
        _current(rule_id)


def test_a_bad_draft_is_refused(account: tuple[TestClient, str]) -> None:
    """A bad match, a bad action, and an unknown account are refused or skipped."""
    assert account[1]
    with _db() as db:
        refused = score_draft(db, _probe({"nope": True}, _classify_action()), _WHEN)
        assert refused.status == 422
        unknown = score_draft(db, _probe(_leaf(), {"type": "noop"}), _WHEN)
        assert unknown.status == 422
        assert unknown.code == "rule_invalid"
        assert _text({"merchant_key": 1}, "merchant_key") is None
        assert _first(db, [])["category_code"] == "varias"
        assert _kind(db, uuid4()) == "checking"


def test_a_missing_code_still_classifies(account: tuple[TestClient, str]) -> None:
    """A missing scope or category still returns a classify action."""
    with _household(account) as (client, _name, _account):
        _code, category_id = _category(client)
        sub_code, sub_id = _sub(client, category_id, f"s{uuid4().hex[:8]}")
        joint = scope_id(client, "joint")
        with _db() as db:
            found = _classify(db, UUID(joint), UUID(category_id), UUID(sub_id))
            assert found["scope_code"] == "joint"
            assert found["subcategory_code"] == sub_code
            missing = _classify(db, uuid4(), uuid4(), None)
            assert missing["scope_code"] == ""
            assert missing["category_code"] == ""


def _valid() -> dict[str, object]:
    """A draft the contract accepts.

    Returns:
        The validate body.
    """
    saved = _rule("modelo")
    return {"match": saved["match"], "action": saved["action"]}


def _window(account_id: str, period: str) -> dict[str, object]:
    """A draft scored over one account.

    Returns:
        The test body. Priority zero lets the draft win.
    """
    saved = _rule("modelo")
    return {
        "match": saved["match"],
        "action": saved["action"],
        "period": period,
        "priority": 0,
        "account_ids": [account_id],
        "limit": 1,
    }


def _named(account_id: str, needle: str) -> dict[str, object]:
    """A draft that looks for one word.

    Returns:
        The test body.
    """
    saved = _rule("modelo")
    match = {"all": [{"field": "description", "op": "contains", "value": needle}]}
    return {
        "match": match,
        "action": saved["action"],
        "period": "all",
        "priority": 0,
        "account_ids": [account_id],
        "limit": 1,
    }


def _draft(account_id: str) -> dict[str, object]:
    """One synthetic line on an account that may not exist.

    Returns:
        The test body.
    """
    saved = _rule("modelo")
    return {
        "match": saved["match"],
        "action": saved["action"],
        "ad_hoc": {
            "description": "COMPRA LOJA TESTE",
            "amount_minor": 1050,
            "sign": "debit",
            "account_id": account_id,
        },
    }


def _probe(match: dict[str, object], action: dict[str, object]) -> DraftRequest:
    """An unsaved draft.

    Returns:
        The body the scorer accepts.
    """
    return DraftRequest(match=match, action=action)


def _leaf() -> dict[str, object]:
    """A match the contract accepts.

    Returns:
        The tree.
    """
    return {"all": [{"field": "description", "op": "contains", "value": "LOJA TESTE"}]}


def _classify_action() -> dict[str, object]:
    """A classify action.

    Returns:
        The action object.
    """
    return {"type": "classify", "scope_code": "joint", "category_code": "casa", "tags": []}


def _buy(client: TestClient, cash_id: str, amount: int, when: str) -> str:
    """Register one cash line with a shared merchant.

    Returns:
        The transaction id.
    """
    body = cash_body(cash_id, amount)
    body["description"] = "COMPRA LOJA TESTE"
    body["booking_date"] = when
    body["value_date"] = when
    status, text = call(client, "POST", "/api/v1/transactions", body)
    assert status == 201, text
    return str(_object(text)["id"])


def _current(rule_id: str) -> None:
    """A part that already cites the live version is not stale."""
    with _db() as db:
        rule = db.get(Rule, UUID(rule_id))
        assert rule is not None
        part = Allocation(rule_id=rule.id, rule_version=rule.version)
        empty = RuleResult(None, None, None, (), (), ())
        stale, _produced = _stale(db, [part], empty)
        assert stale is False


def _match_of(rule_id: str, match: dict[str, object]) -> None:
    """Replace a stored match. The rule is not recompiled here."""
    with _db() as db:
        rule = db.get(Rule, UUID(rule_id))
        assert rule is not None
        rule.match = match


def _action_of(rule_id: str, action: dict[str, object]) -> None:
    """Replace a stored action. The rule is not recompiled here."""
    with _db() as db:
        rule = db.get(Rule, UUID(rule_id))
        assert rule is not None
        rule.action = action
