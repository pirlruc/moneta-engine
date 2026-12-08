"""Rule lifecycle. A rule does not register a line."""

from fastapi.testclient import TestClient

from import_support import _household
from ledger_support import call, code_of
from rule_lifecycle_support import (
    _archive,
    _field,
    _patch,
    _rule,
    _token,
)


def test_an_anonymous_rule_list_is_refused(account: tuple[TestClient, str]) -> None:
    """A rule list without a session is refused."""
    client, _name = account
    sent = client.get("/api/v1/rules")
    assert sent.status_code == 401


def test_a_rule_is_saved_and_edited_with_if_match(account: tuple[TestClient, str]) -> None:
    """Create, refuse a stale version, then edit the current one."""
    with _household(account) as (client, _name, _account):
        status, text = call(client, "POST", "/api/v1/rules", _rule(f"regra {_token()}"))
        assert status == 201, text
        rule_id = _field(text, "id")
        _stale(client, rule_id)
        _disable(client, rule_id)
        _archive(client, rule_id)


def _stale(client: TestClient, rule_id: str) -> None:
    """A missing header and a stale version write nothing."""
    missing, refused = _patch(client, rule_id, "1", {"enabled": False}, header=False)
    assert missing == 428
    assert code_of(refused) == "precondition_required"
    stale, conflict = _patch(client, rule_id, "9", {"enabled": False})
    assert stale == 412
    assert code_of(conflict) == "rule_version_conflict"


def _disable(client: TestClient, rule_id: str) -> None:
    """The current version can turn the rule off."""
    edited, body = _patch(client, rule_id, "1", {"enabled": False})
    assert edited == 200, body
    assert '"version":2' in body
    assert '"enabled":false' in body
