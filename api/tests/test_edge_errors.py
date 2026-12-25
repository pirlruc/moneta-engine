"""An error nobody planned for answers a problem and tells neither the client nor the log."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from edge_support import HEADERS


def test_an_unexpected_error_says_nothing(
    app: FastAPI,
    client: TestClient,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The answer is a problem with every header, and the message is in no log."""

    @app.get("/api/v1/boom/{name}")
    def boom(name: str) -> None:
        raise RuntimeError(f"SECRET {name}")

    sent = client.get("/api/v1/boom/PATHVALUE")
    assert sent.status_code == 500
    assert sent.headers["content-type"] == "application/problem+json"
    assert sent.json()["code"] == "internal_error"
    assert {name: sent.headers.get(name) for name in HEADERS} == HEADERS
    _check_log(capsys, caplog)


def _check_log(capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture) -> None:
    """The type and the route template are logged, and neither the message nor the path value."""
    captured = capsys.readouterr()
    written = captured.out + captured.err + caplog.text
    assert "SECRET" not in written
    assert "PATHVALUE" not in written
    assert '"type": "RuntimeError"' in captured.err
    assert "/api/v1/boom/{name}" in captured.err
