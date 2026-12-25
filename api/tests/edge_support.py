"""An application and a client for the checks of the HTTP edge."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from auth_support import database_url, settings_for
from moneta.app import create_app

HEADERS = {
    "cache-control": "no-store",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "content-security-policy": "default-src 'none'; frame-ancestors 'none'",
    "cross-origin-resource-policy": "same-origin",
    "strict-transport-security": "max-age=31536000",
}


@pytest.fixture(name="app")
def fixture_app() -> FastAPI:
    """The application on the test database."""
    return create_app(settings_for(database_url()))


@pytest.fixture(name="client")
def fixture_client(app: FastAPI) -> Iterator[TestClient]:
    """A client that answers a server error instead of raising it."""
    with TestClient(app, base_url="https://testserver", raise_server_exceptions=False) as made:
        yield made
