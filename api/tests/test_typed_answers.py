"""Declaring response models changed no answer: the whole JSON of each converted route."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from pydantic import ValidationError

from auth_support import PHRASE, csrf, sign_in
from json_support import document, documents
from moneta.http import send
from moneta.schemas.base import StatusView

_API = "/api/v1"


def _body(response: Response) -> dict[str, object]:
    """Read an answer.

    Returns:
        The JSON object.
    """
    return document(response.text)


def _listed(client: TestClient, path: str, row_id: object) -> object:
    """Follow the pages of a list until a row is found.

    Returns:
        The row.

    Raises:
        AssertionError: No page holds it.
    """
    cursor = ""
    while True:
        page = _body(client.get(path, params={"limit": 200, "cursor": cursor}))
        assert sorted(page) == ["items", "next_cursor"]
        for item in documents(page["items"]):
            if item["id"] == row_id:
                return item
        if page["next_cursor"] is None:
            raise AssertionError(row_id)
        cursor = str(page["next_cursor"])


def test_health_ready_and_the_session_answers(account: tuple[TestClient, str]) -> None:
    """Sign-in, the current user, and the two probes."""
    client, username = account
    assert _body(client.get(f"{_API}/health")) == {"status": "ok"}
    sent = client.post(f"{_API}/auth/login", json={"username": username, "password": PHRASE})
    user = _body(sent)
    expected = {"id": user["id"], "username": username, "display_name": "Ada"}
    assert user == expected | {"locale": "pt-PT"}
    assert _body(client.get(f"{_API}/auth/me")) == user
    changed = client.patch(f"{_API}/auth/me", json={"locale": "en"}, headers=csrf(client))
    assert _body(changed) == expected | {"locale": "en"}
    assert _body(client.get(f"{_API}/ready")) == {"status": "ready"}
    left = client.post(f"{_API}/auth/logout", headers=csrf(client))
    assert (left.status_code, left.content) == (204, b"")
    sign_in(client, username)
    new = {"current_password": PHRASE, "new_password": "a-different-secret"}
    done = client.post(f"{_API}/auth/password", json=new, headers=csrf(client))
    assert (done.status_code, done.content) == (204, b"")


def test_member_answers(account: tuple[TestClient, str]) -> None:
    """Create, edit, and list a member."""
    client, username = account
    sign_in(client, username)
    draft = {"display_name": "Bea", "kind": "adult", "is_settlement_party": True}
    made = client.post(f"{_API}/members", json=draft, headers=csrf(client))
    row = _body(made)
    assert made.status_code == 201
    assert row == draft | {"id": row["id"], "active": True}
    edited = client.patch(
        f"{_API}/members/{row['id']}", json={"active": False}, headers=csrf(client)
    )
    assert _body(edited) == row | {"active": False}
    assert _listed(client, f"{_API}/members", row["id"]) == row | {"active": False}


def test_scope_and_share_answers(account: tuple[TestClient, str]) -> None:
    """Create, rename, share, and list a scope. A label without English has no `en`."""
    client, username = account
    sign_in(client, username)
    member = _body(
        client.post(
            f"{_API}/members",
            json={"display_name": "Cai", "kind": "adult"},
            headers=csrf(client),
        )
    )
    code = f"s_{uuid4().hex[:10]}"
    draft = {"code": code, "label": {"pt-PT": "Casa"}, "kind": "joint"}
    made = client.post(f"{_API}/scopes", json=draft, headers=csrf(client))
    row = _body(made)
    assert made.status_code == 201
    assert row == draft | {"id": row["id"], "member_id": None}
    label = {"pt-PT": "Lar", "en": "Home"}
    renamed = client.patch(
        f"{_API}/scopes/{row['id']}", json={"label": label}, headers=csrf(client)
    )
    assert _body(renamed) == row | {"label": label}
    shares = [{"member_id": member["id"], "share_bp": 10000, "valid_from": "2026-01-01"}]
    put = client.put(
        f"{_API}/scopes/{row['id']}/shares", json={"shares": shares}, headers=csrf(client)
    )
    assert _body(put) == {"shares": shares}
    assert _listed(client, f"{_API}/scopes", row["id"]) == row | {"label": label}


def test_account_answers(account: tuple[TestClient, str]) -> None:
    """Create, replace, and list an account."""
    client, username = account
    sign_in(client, username)
    draft = {"name": "Card", "kind": "credit_card", "institution": "Bank", "currency": "EUR"}
    made = client.post(f"{_API}/accounts", json=draft, headers=csrf(client))
    row = _body(made)
    assert made.status_code == 201
    assert row == draft | {"id": row["id"], "default_scope_id": None}
    changed = draft | {"name": "Other card"}
    edited = client.patch(f"{_API}/accounts/{row['id']}", json=changed, headers=csrf(client))
    assert _body(edited) == row | {"name": "Other card"}
    assert _listed(client, f"{_API}/accounts", row["id"]) == row | {"name": "Other card"}


def test_a_document_that_does_not_fit_is_not_sent() -> None:
    """A route cannot send a key its model does not name."""
    with pytest.raises(ValidationError):
        send(StatusView, {"status": "ok", "more": "x"})
