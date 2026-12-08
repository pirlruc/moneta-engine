"""Saved splits. A template does not register a line."""

from uuid import uuid4

from fastapi.testclient import TestClient

from import_support import _household
from ledger_support import call, code_of


def test_a_template_is_listed_after_it_is_saved(account: tuple[TestClient, str]) -> None:
    """A saved split appears on the next page."""
    with _household(account) as (client, _name, _account):
        title = f"modelo {uuid4().hex[:8]}"
        status, text = call(client, "POST", "/api/v1/split-templates", _body(title))
        assert status == 201, text
        listed, page = call(client, "GET", "/api/v1/split-templates")
        assert listed == 200
        assert title in page


def test_a_repeated_name_is_a_conflict(account: tuple[TestClient, str]) -> None:
    """Two templates cannot share a name."""
    with _household(account) as (client, _name, _account):
        title = f"modelo {uuid4().hex[:8]}"
        first, _text = call(client, "POST", "/api/v1/split-templates", _body(title))
        assert first == 201
        status, text = call(client, "POST", "/api/v1/split-templates", _body(title))
        assert status == 409
        assert code_of(text) == "conflict"


def test_percents_must_cover_the_line(account: tuple[TestClient, str]) -> None:
    """A percent split with a gap and no remainder is refused."""
    with _household(account) as (client, _name, _account):
        body = _body(f"modelo {uuid4().hex[:8]}")
        body["parts"] = [_percent(5000)]
        status, text = call(client, "POST", "/api/v1/split-templates", body)
        assert status == 422
        assert code_of(text) == "percent_sum"


def test_an_unknown_scope_is_refused(account: tuple[TestClient, str]) -> None:
    """A part cannot name a scope that does not exist."""
    with _household(account) as (client, _name, _account):
        body = _body(f"modelo {uuid4().hex[:8]}")
        body["parts"] = [
            {
                "part": "fixed",
                "minor": 3500,
                "scope_code": "nosuch",
                "category_code": "casa",
                "tags": [],
            },
            _remainder("varias"),
        ]
        status, text = call(client, "POST", "/api/v1/split-templates", body)
        assert status == 422
        assert code_of(text) == "scope_required"


def _body(name: str) -> dict[str, object]:
    """A fixed amount and a remainder. The name is synthetic.

    Returns:
        The request body.
    """
    return {"name": name, "parts": [_fixed(3500, "casa"), _remainder("varias")]}


def _fixed(minor: int, category: str) -> dict[str, object]:
    """One fixed part.

    Returns:
        The part.
    """
    return {
        "part": "fixed",
        "minor": minor,
        "scope_code": "joint",
        "category_code": category,
        "tags": [],
    }


def _remainder(category: str) -> dict[str, object]:
    """The remainder part.

    Returns:
        The part.
    """
    return {
        "part": "remainder",
        "scope_code": "joint",
        "category_code": category,
        "tags": [],
    }


def _percent(bp: int) -> dict[str, object]:
    """One percent part.

    Returns:
        The part.
    """
    return {"part": "percent", "bp": bp, "scope_code": "joint", "category_code": "casa", "tags": []}
