"""Rule lifecycle. A rule does not register a line."""

from fastapi.testclient import TestClient

from import_support import _household
from ledger_support import call, code_of
from rule_lifecycle_support import (
    _archive,
    _field,
    _group,
    _number,
    _priority,
    _rule,
    _saved,
    _token,
)


def test_reorder_requires_the_current_ruleset_and_every_active_id(
    account: tuple[TestClient, str],
) -> None:
    """A stale version writes nothing. A full list rewrites priorities."""
    with _household(account) as (client, _name, _account):
        first = _saved(client)
        second = _saved(client)
        version = _number(second[1], "ruleset_version")
        stale, text = call(
            client,
            "POST",
            "/api/v1/rules:reorder",
            {"ruleset_version": version - 1, "ordered_ids": [first[0], second[0]]},
        )
        assert stale == 409
        assert code_of(text) == "ruleset_changed"
        partial, refused = call(
            client,
            "POST",
            "/api/v1/rules:reorder",
            {"ruleset_version": version, "ordered_ids": [first[0]]},
        )
        assert partial == 422
        assert code_of(refused) == "rule_order_invalid"
        ordered, done = call(
            client,
            "POST",
            "/api/v1/rules:reorder",
            {"ruleset_version": version, "ordered_ids": [second[0], first[0]]},
        )
        assert ordered == 200, done
        _priority(client, second[0], 10)
        _priority(client, first[0], 20)
        _archive(client, first[0])
        _archive(client, second[0])


def test_archive_restore_duplicate_and_bulk(account: tuple[TestClient, str]) -> None:
    """Archive clears priority, restore puts the rule last, and bulk can disable it."""
    with _household(account) as (client, _name, _account):
        rule_id = _round_trip(client)
        _copy_and_disable(client, rule_id)


def test_a_group_can_hold_a_rule(account: tuple[TestClient, str]) -> None:
    """A group is a folder. The rule stores its id."""
    with _household(account) as (client, _name, _account):
        group_id = _group(client)
        body = _rule(f"regra {_token()}")
        body["group_id"] = group_id
        saved, rule = call(client, "POST", "/api/v1/rules", body)
        assert saved == 201, rule
        assert group_id in rule
        _archive(client, _field(rule, "id"))


def test_an_invalid_rule_is_refused(account: tuple[TestClient, str]) -> None:
    """A leaf at the root and an unknown category are refused."""
    with _household(account) as (client, _name, _account):
        leaf = _rule(f"regra {_token()}")
        leaf["match"] = {"field": "description", "op": "contains", "value": "LOJA TESTE"}
        status, text = call(client, "POST", "/api/v1/rules", leaf)
        assert status == 422
        assert code_of(text) == "rule_invalid"
        unknown = _rule(f"regra {_token()}")
        unknown["action"] = {"type": "classify", "category_code": "nosuch", "tags": []}
        refused, body = call(client, "POST", "/api/v1/rules", unknown)
        assert refused == 422
        assert code_of(body) == "rule_reference_invalid"


def _round_trip(client: TestClient) -> str:
    """Archive a rule and put it back.

    Returns:
        The rule id.
    """
    rule_id, _text = _saved(client)
    archived, body = call(client, "POST", f"/api/v1/rules/{rule_id}:archive")
    assert archived == 200, body
    assert '"priority":null' in body
    restored, again = call(client, "POST", f"/api/v1/rules/{rule_id}:restore")
    assert restored == 200, again
    assert '"priority":null' not in again
    return rule_id


def _copy_and_disable(client: TestClient, rule_id: str) -> None:
    """Duplicate a rule, disable the copy, then archive both."""
    copied, duplicate = call(client, "POST", f"/api/v1/rules/{rule_id}:duplicate")
    assert copied == 201, duplicate
    assert "copy" in duplicate
    copy_id = _field(duplicate, "id")
    status, bulk = call(client, "POST", "/api/v1/rules:bulk", {"ids": [copy_id], "op": "disable"})
    assert status == 200, bulk
    read, current = call(client, "GET", f"/api/v1/rules/{copy_id}")
    assert read == 200
    assert '"enabled":false' in current
    _archive(client, rule_id)
    _archive(client, copy_id)
