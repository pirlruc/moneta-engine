"""Login rate limit and the exponential lockout."""

from fastapi.testclient import TestClient

from auth_support import PHRASE, Clock


def test_the_fifth_failure_locks_the_account(
    account: tuple[TestClient, str],
    clock: Clock,
) -> None:
    """Five bad passwords lock the user, including a later correct password."""
    client, username = account
    for _ in range(4):
        response = client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": "not-the-password"},
        )
        assert response.status_code == 401
    locked = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": "not-the-password"},
    )
    assert locked.status_code == 429
    assert locked.json()["code"] == "locked"
    still = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": PHRASE},
    )
    assert still.status_code == 429
    assert still.json()["code"] == "locked"
    clock.advance(minutes=1)
    opened = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": PHRASE},
    )
    assert opened.status_code == 200


def test_six_attempts_from_one_address_are_rate_limited(
    account: tuple[TestClient, str],
    clock: Clock,
) -> None:
    """The sixth attempt in a minute is refused before the password is checked."""
    client, _username = account
    for _ in range(5):
        response = client.post(
            "/api/v1/auth/login",
            json={"username": "nobody-else", "password": "not-the-password"},
        )
        assert response.status_code == 401
    limited = client.post(
        "/api/v1/auth/login",
        json={"username": "nobody-else", "password": "not-the-password"},
    )
    assert limited.status_code == 429
    assert limited.json()["code"] == "rate_limited"
    clock.advance(seconds=61)
    later = client.post(
        "/api/v1/auth/login",
        json={"username": "nobody-else", "password": "not-the-password"},
    )
    assert later.status_code == 401
