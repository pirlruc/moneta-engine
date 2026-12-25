"""What every response carries, and what a request may not do, before any route runs."""

import pytest
from fastapi.testclient import TestClient

from auth_support import database_url, settings_for
from edge_support import HEADERS
from moneta.app import create_app

_LOGIN = "/api/v1/auth/login"


def test_a_chunked_body_over_the_cap_is_refused(client: TestClient) -> None:
    """A body with no declared length is counted while it arrives."""
    chunks = (b" " * 65_536 for _ in range(17))
    sent = client.post(_LOGIN, content=chunks, headers={"content-type": "application/json"})
    assert "content-length" not in sent.request.headers
    assert sent.status_code == 413
    assert sent.json()["code"] == "body_too_large"


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_the_api_description_is_not_served(client: TestClient, path: str) -> None:
    """The committed document is the description. The service does not publish it."""
    assert client.get(path).status_code == 404


def test_a_refusal_carries_the_security_headers(client: TestClient) -> None:
    """A 401 has the content policy and the transport rule."""
    sent = client.get("/api/v1/auth/me")
    assert sent.status_code == 401
    assert {name: sent.headers.get(name) for name in HEADERS} == HEADERS


def test_plain_cookies_send_no_transport_rule() -> None:
    """Without secure cookies the service may be reached over plain HTTP."""
    settings = settings_for(database_url()).model_copy(update={"cookie_secure": False})
    with TestClient(create_app(settings)) as made:
        sent = made.get("/api/v1/health")
    assert "strict-transport-security" not in sent.headers
    assert sent.headers["referrer-policy"] == "no-referrer"


def test_a_nul_byte_is_refused(client: TestClient) -> None:
    """The database cannot store a NUL. The answer is the invalid-body problem."""
    sent = client.post(_LOGIN, json={"username": "a\u0000b", "password": "x" * 12})
    assert sent.status_code == 422
    assert sent.json()["code"] == "invalid_body"
