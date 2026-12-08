"""Rule lifecycle. A rule does not register a line."""

from fastapi.testclient import TestClient

from import_support import _household
from ledger_support import call, code_of
from rule_lifecycle_support import (
    _active,
    _archive,
    _category,
    _field,
    _rule,
    _sub,
    _template,
    _token,
)


def test_a_category_used_by_a_rule_stays_active(account: tuple[TestClient, str]) -> None:
    """Deactivating a referenced category is refused unless the rule is disabled."""
    with _household(account) as (client, _name, _account):
        code, category_id = _category(client)
        rule_id = _on_category(client, code)
        _refuse_then_disable(client, category_id, rule_id)


def test_a_merge_rewrites_the_rule(account: tuple[TestClient, str]) -> None:
    """Merging subcategories records a revision and points the rule at the survivor."""
    with _household(account) as (client, _name, _account):
        _merge_case(client)


def test_a_template_used_by_a_rule_is_kept(account: tuple[TestClient, str]) -> None:
    """Deleting a referenced template is refused unless the rule is disabled."""
    with _household(account) as (client, _name, _account):
        title = f"modelo {_token()}"
        created, template = call(client, "POST", "/api/v1/split-templates", _template(title))
        assert created == 201, template
        template_id = _field(template, "id")
        body = _rule(f"regra {_token()}")
        body["action"] = {"type": "split", "template_id": template_id}
        saved, rule = call(client, "POST", "/api/v1/rules", body)
        assert saved == 201, rule
        blocked, text = call(client, "DELETE", f"/api/v1/split-templates/{template_id}")
        assert blocked == 409
        assert code_of(text) == "referenced_by_rules"
        removed, done = call(
            client,
            "DELETE",
            f"/api/v1/split-templates/{template_id}?disable_rules=true",
        )
        assert removed == 204, done
        _archive(client, _field(rule, "id"))


def _on_category(client: TestClient, code: str) -> str:
    """Save a rule for one category.

    Returns:
        The rule id.
    """
    body = _rule(f"regra {_token()}")
    body["action"] = {"type": "classify", "category_code": code, "tags": []}
    saved, rule = call(client, "POST", "/api/v1/rules", body)
    assert saved == 201, rule
    return _field(rule, "id")


def _refuse_then_disable(client: TestClient, category_id: str, rule_id: str) -> None:
    """A referenced category stays active until the rule is disabled."""
    blocked, text = _active(client, category_id, False)
    assert blocked == 409
    assert code_of(text) == "referenced_by_rules"
    allowed, done = _active(client, category_id, True)
    assert allowed == 200, done
    read, current = call(client, "GET", f"/api/v1/rules/{rule_id}")
    assert read == 200
    assert '"enabled":false' in current
    _archive(client, rule_id)


def _merge_case(client: TestClient) -> None:
    """Merge two subcategories and read the rewritten rule."""
    code, category_id = _category(client)
    source = _sub(client, category_id, f"s{_token()}")
    target = _sub(client, category_id, f"t{_token()}")
    rule_id = _on_subcategory(client, code, source[0])
    merged, text = call(
        client,
        "POST",
        f"/api/v1/subcategories/{source[1]}:merge",
        {"into_id": target[1]},
    )
    assert merged == 200, text
    _merged(client, rule_id, target[0])


def _on_subcategory(client: TestClient, code: str, subcategory: str) -> str:
    """Save a rule for one subcategory.

    Returns:
        The rule id.
    """
    body = _rule(f"regra {_token()}")
    body["action"] = {
        "type": "classify",
        "category_code": code,
        "subcategory_code": subcategory,
        "tags": [],
    }
    saved, rule = call(client, "POST", "/api/v1/rules", body)
    assert saved == 201, rule
    return _field(rule, "id")


def _merged(client: TestClient, rule_id: str, target: str) -> None:
    """The rule names the surviving subcategory and records the merge."""
    read, current = call(client, "GET", f"/api/v1/rules/{rule_id}")
    assert read == 200, current
    assert target in current
    history, revisions = call(client, "GET", f"/api/v1/rules/{rule_id}/revisions")
    assert history == 200
    assert "merge" in revisions
    _archive(client, rule_id)
