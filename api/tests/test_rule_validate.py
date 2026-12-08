"""An unsaved rule can be checked. Checking it does not save it."""

from fastapi.testclient import TestClient

from import_support import _household
from ledger_support import call, code_of, count_of
from rule_lifecycle_support import _rule


def test_a_valid_draft_is_not_saved(account: tuple[TestClient, str]) -> None:
    """Validate accepts a classify draft and leaves the rule list alone."""
    with _household(account) as (client, _name, _account):
        before, page = call(client, "GET", "/api/v1/rules")
        assert before == 200, page
        status, text = call(client, "POST", "/api/v1/rules:validate", _draft())
        assert status == 200, text
        assert '"valid":true' in text or '"valid": true' in text
        after, listed = call(client, "GET", "/api/v1/rules")
        assert after == 200, listed
        assert count_of(listed) == count_of(page)


def test_an_invalid_pattern_is_refused(account: tuple[TestClient, str]) -> None:
    """A broken pattern is invalid_regex and nothing is saved."""
    with _household(account) as (client, _name, _account):
        body = _draft()
        body["match"] = {"all": [{"field": "description", "op": "regex", "value": "("}]}
        status, text = call(client, "POST", "/api/v1/rules:validate", body)
        assert status == 422, text
        assert code_of(text) == "invalid_regex"


def test_a_draft_needs_a_window_or_a_line(account: tuple[TestClient, str]) -> None:
    """A test with neither a period nor a synthetic line is refused."""
    with _household(account) as (client, _name, _account):
        status, text = call(client, "POST", "/api/v1/rules:test", _draft())
        assert status == 422, text
        assert code_of(text) == "invalid_body"


def test_an_unknown_action_is_refused(account: tuple[TestClient, str]) -> None:
    """A draft whose action type is unknown is rule_invalid."""
    with _household(account) as (client, _name, _account):
        body = _draft()
        body["action"] = {"type": "noop"}
        status, text = call(client, "POST", "/api/v1/rules:validate", body)
        assert status == 422, text
        assert code_of(text) == "rule_invalid"


def _draft() -> dict[str, object]:
    """The match and action of a synthetic rule.

    Returns:
        The validate body.
    """
    saved = _rule("modelo")
    return {"match": saved["match"], "action": saved["action"]}
