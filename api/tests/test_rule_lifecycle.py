"""Rule lifecycle. A rule does not register a line."""

from fastapi.testclient import TestClient

from import_support import _household
from ledger_support import call, code_of
from rule_lifecycle_support import (
    _archive,
    _field,
    _group,
    _patch,
    _rule,
    _saved,
    _token,
)


def test_a_saved_rule_is_listed_and_a_revision_can_be_restored(
    account: tuple[TestClient, str],
) -> None:
    """The list finds the rule, and restoring a revision appends a new version."""
    with _household(account) as (client, _name, _account):
        rule_id, text = _saved(client)
        name = _field(text, "name")
        listed, page = call(client, "GET", "/api/v1/rules", params={"q": name})
        assert listed == 200, page
        assert name in page
        _renamed(client, rule_id)
        restored, body = call(
            client,
            "POST",
            f"/api/v1/rules/{rule_id}:restore-revision",
            {"version": 1},
        )
        assert restored == 200, body
        assert name in body
        _archive(client, rule_id)


def test_bad_list_filters_are_refused(account: tuple[TestClient, str]) -> None:
    """An unknown origin and a bad cursor are refused."""
    with _household(account) as (client, _name, _account):
        status, text = call(client, "GET", "/api/v1/rules", params={"origin": "nope"})
        assert status == 422
        assert code_of(text) == "invalid_body"
        cursor, body = call(client, "GET", "/api/v1/rules", params={"cursor": "nope"})
        assert cursor == 422
        assert code_of(body) == "invalid_cursor"


def test_a_repeated_name_and_a_bad_pattern_are_refused(account: tuple[TestClient, str]) -> None:
    """A second rule cannot take the same name, and a broken pattern is refused."""
    with _household(account) as (client, _name, _account):
        rule_id, text = _saved(client)
        name = _field(text, "name")
        again, conflict = call(client, "POST", "/api/v1/rules", _rule(name))
        assert again == 409
        assert code_of(conflict) == "conflict"
        broken = _rule(f"regra {_token()}")
        broken["match"] = {"all": [{"field": "description", "op": "regex", "value": "("}]}
        status, refused = call(client, "POST", "/api/v1/rules", broken)
        assert status == 422
        assert code_of(refused) == "invalid_regex"
        _archive(client, rule_id)


def test_bulk_can_move_a_rule_into_a_group(account: tuple[TestClient, str]) -> None:
    """A group can be switched off, and a bulk move stores its id."""
    with _household(account) as (client, _name, _account):
        group_id = _group(client)
        rule_id, _text = _saved(client)
        moved, text = call(
            client,
            "POST",
            "/api/v1/rules:bulk",
            {"ids": [rule_id], "op": "move", "group_id": group_id},
        )
        assert moved == 200, text
        read, body = call(client, "GET", f"/api/v1/rules/{rule_id}")
        assert read == 200
        assert group_id in body
        _archive(client, rule_id)


def _renamed(client: TestClient, rule_id: str) -> None:
    """Change the name so a later restore has something to undo."""
    edited, body = _patch(client, rule_id, "1", {"name": f"regra {_token()}"})
    assert edited == 200, body
