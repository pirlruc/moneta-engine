"""Signing out requires the CSRF header and then forgets the session."""

from fastapi.testclient import TestClient

from auth_support import csrf, sign_in


def test_logout_requires_csrf_and_then_ends_the_session(
    account: tuple[TestClient, str],
) -> None:
    """A missing header and a wrong header are different refusals."""
    client, username = account
    sign_in(client, username)
    missing = client.post("/api/v1/auth/logout")
    mismatched = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": "nope"})
    done = client.post("/api/v1/auth/logout", headers=csrf(client))
    afterwards = client.get("/api/v1/auth/me")
    assert missing.status_code == 403
    assert missing.json()["code"] == "csrf_required"
    assert mismatched.status_code == 403
    assert mismatched.json()["code"] == "csrf_mismatch"
    assert done.status_code == 204
    assert afterwards.status_code == 401
