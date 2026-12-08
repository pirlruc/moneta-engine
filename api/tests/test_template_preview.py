"""Previewing a split proposes amounts and does not register a line."""

from uuid import uuid4

from fastapi.testclient import TestClient

from import_support import _household, _object, _txn_count
from ledger_support import call, code_of


def test_a_preview_splits_the_amount(account: tuple[TestClient, str]) -> None:
    """Fixed parts keep their amount and the remainder takes the rest."""
    with _household(account) as (client, _name, _account):
        before = _txn_count()
        status, text = call(client, "POST", "/api/v1/split-templates:preview", _preview())
        assert status == 200, text
        assert '"amount_minor":-3500' in text
        assert '"amount_minor":-6500' in text
        assert '"source":"template"' in text
        assert _txn_count() == before


def test_a_saved_template_can_be_previewed(account: tuple[TestClient, str]) -> None:
    """Preview by id uses the stored parts."""
    with _household(account) as (client, _name, _account):
        saved, text = call(client, "POST", "/api/v1/split-templates", _saved())
        assert saved == 201, text
        template_id = str(_object(text)["id"])
        status, preview = call(
            client,
            "POST",
            "/api/v1/split-templates:preview",
            {"template_id": template_id, "amount_minor": -10000},
        )
        assert status == 200, preview
        assert '"amount_minor":-3500' in preview


def test_a_preview_needs_one_source(account: tuple[TestClient, str]) -> None:
    """A preview names a saved template or sends parts, not both and not neither."""
    with _household(account) as (client, _name, _account):
        missing, missing_text = call(
            client, "POST", "/api/v1/split-templates:preview", {"amount_minor": -1000}
        )
        assert missing == 422, missing_text
        both, both_text = call(
            client,
            "POST",
            "/api/v1/split-templates:preview",
            {"amount_minor": -1000, "template_id": str(uuid4()), "parts": _parts()},
        )
        assert both == 422, both_text


def test_an_unknown_template_is_not_found(account: tuple[TestClient, str]) -> None:
    """A preview of a missing id does not invent parts."""
    with _household(account) as (client, _name, _account):
        status, text = call(
            client,
            "POST",
            "/api/v1/split-templates:preview",
            {"amount_minor": -1000, "template_id": str(uuid4())},
        )
        assert status == 404
        assert code_of(text) == "not_found"


def test_a_preview_refuses_percents_that_do_not_cover_the_line(
    account: tuple[TestClient, str],
) -> None:
    """Percents without a remainder have to sum to the whole line."""
    with _household(account) as (client, _name, _account):
        status, text = call(
            client,
            "POST",
            "/api/v1/split-templates:preview",
            {"amount_minor": -1000, "parts": [_percent()]},
        )
        assert status == 422
        assert code_of(text) == "percent_sum"


def test_fixed_parts_larger_than_the_line_are_refused(account: tuple[TestClient, str]) -> None:
    """A fixed part cannot exceed the amount being previewed."""
    with _household(account) as (client, _name, _account):
        body = _preview()
        body["amount_minor"] = -100
        status, text = call(client, "POST", "/api/v1/split-templates:preview", body)
        assert status == 422
        assert code_of(text) == "fixed_exceeds"


def test_a_template_can_be_removed(account: tuple[TestClient, str]) -> None:
    """Delete removes the saved split."""
    with _household(account) as (client, _name, _account):
        saved, text = call(client, "POST", "/api/v1/split-templates", _saved())
        assert saved == 201, text
        template_id = str(_object(text)["id"])
        status, _body = call(client, "DELETE", f"/api/v1/split-templates/{template_id}")
        assert status == 204
        missing, problem = call(client, "PATCH", f"/api/v1/split-templates/{template_id}", _saved())
        assert missing == 404
        assert code_of(problem) == "not_found"


def _preview() -> dict[str, object]:
    """A preview of the synthetic fixed-and-remainder split.

    Returns:
        The request body.
    """
    return {"amount_minor": -10000, "parts": _parts()}


def _saved() -> dict[str, object]:
    """A template with a unique synthetic name.

    Returns:
        The request body.
    """
    return {"name": f"modelo {uuid4().hex[:8]}", "parts": _parts()}


def _parts() -> list[dict[str, object]]:
    """Fixed 35.00 and the remainder, both on the seeded joint scope.

    Returns:
        The parts.
    """
    return [
        {
            "part": "fixed",
            "minor": 3500,
            "scope_code": "joint",
            "category_code": "casa",
            "tags": [],
        },
        {"part": "remainder", "scope_code": "joint", "category_code": "varias", "tags": []},
    ]


def _percent() -> dict[str, object]:
    """Half of a line, with no remainder.

    Returns:
        The part.
    """
    return {
        "part": "percent",
        "bp": 5000,
        "scope_code": "joint",
        "category_code": "casa",
        "tags": [],
    }
