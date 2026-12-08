"""Refusals and part kinds for a saved split."""

from uuid import uuid4

from fastapi.testclient import TestClient

from import_support import _household, _object
from ledger_support import call, code_of
from test_templates import _body, _percent, _remainder


def test_a_blank_name_is_refused(account: tuple[TestClient, str]) -> None:
    """A name that is only spaces is refused."""
    with _household(account) as (client, _name, _account):
        body = _body(f"modelo {uuid4().hex[:8]}")
        body["name"] = " "
        status, text = call(client, "POST", "/api/v1/split-templates", body)
        assert status == 422
        assert code_of(text) == "invalid_body"


def test_an_empty_patch_is_refused(account: tuple[TestClient, str]) -> None:
    """A patch has to name the name or the parts."""
    with _household(account) as (client, _name, _account):
        template_id = _saved(client)
        status, text = call(client, "PATCH", f"/api/v1/split-templates/{template_id}", {})
        assert status == 422, text


def test_parts_can_be_replaced_without_a_rename(account: tuple[TestClient, str]) -> None:
    """A patch may send only the parts."""
    with _household(account) as (client, _name, _account):
        template_id = _saved(client)
        status, text = call(
            client,
            "PATCH",
            f"/api/v1/split-templates/{template_id}",
            {"parts": [_remainder("varias")]},
        )
        assert status == 200, text
        assert "varias" in text


def test_a_duplicate_rename_is_a_conflict(account: tuple[TestClient, str]) -> None:
    """Two templates cannot share a name."""
    with _household(account) as (client, _name, _account):
        stem = uuid4().hex[:8]
        _saved(client, f"modelo {stem} a")
        second = _saved(client, f"modelo {stem} b")
        status, text = call(
            client,
            "PATCH",
            f"/api/v1/split-templates/{second}",
            {"name": f"modelo {stem} a"},
        )
        assert status == 409
        assert code_of(text) == "conflict"


def test_a_missing_template_cannot_be_deleted(account: tuple[TestClient, str]) -> None:
    """Delete of an unknown id is not found."""
    with _household(account) as (client, _name, _account):
        status, text = call(client, "DELETE", f"/api/v1/split-templates/{uuid4()}")
        assert status == 404
        assert code_of(text) == "not_found"


def test_percent_and_ratio_parts_are_stored(account: tuple[TestClient, str]) -> None:
    """Percent and ratio parts round-trip through the JSON column."""
    with _household(account) as (client, _name, _account):
        percent, percent_text = call(client, "POST", "/api/v1/split-templates", _shares("percent"))
        assert percent == 201, percent_text
        assert '"bp":5000' in percent_text
        ratio, ratio_text = call(client, "POST", "/api/v1/split-templates", _shares("ratio"))
        assert ratio == 201, ratio_text
        assert '"weight":1' in ratio_text


def test_a_page_follows_the_cursor(account: tuple[TestClient, str]) -> None:
    """The second page starts after the cursor."""
    with _household(account) as (client, _name, _account):
        _saved(client)
        _saved(client)
        status, first = call(client, "GET", "/api/v1/split-templates?limit=1")
        assert status == 200, first
        cursor = _object(first)["next_cursor"]
        assert isinstance(cursor, str)
        again, second = call(client, "GET", f"/api/v1/split-templates?limit=1&cursor={cursor}")
        assert again == 200, second


def test_bad_parts_are_refused_on_update(account: tuple[TestClient, str]) -> None:
    """A patch whose percents do not cover the line is refused."""
    with _household(account) as (client, _name, _account):
        template_id = _saved(client)
        status, text = call(
            client,
            "PATCH",
            f"/api/v1/split-templates/{template_id}",
            {"parts": [_percent(5000)]},
        )
        assert status == 422
        assert code_of(text) == "percent_sum"


def _saved(client: TestClient, name: str | None = None) -> str:
    """Store one remainder template.

    Returns:
        The template id.
    """
    chosen = name if name is not None else f"modelo {uuid4().hex[:8]}"
    status, text = call(client, "POST", "/api/v1/split-templates", _body(chosen))
    assert status == 201, text
    return str(_object(text)["id"])


def _shares(kind: str) -> dict[str, object]:
    """Two equal shares. The name is synthetic.

    Returns:
        The request body.
    """
    key = "bp" if kind == "percent" else "weight"
    one = {"part": kind, key: 5000 if kind == "percent" else 1, **_label()}
    return {"name": f"modelo {uuid4().hex[:8]}", "parts": [one, dict(one)]}


def _label() -> dict[str, object]:
    """The seeded codes a part may name.

    Returns:
        The common fields.
    """
    return {"scope_code": "joint", "category_code": "casa", "tags": []}
