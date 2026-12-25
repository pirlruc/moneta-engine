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
    """The sixth attempt in a minute is refused, whatever the name."""
    client, _username = account

    def try_name(name: str) -> tuple[int, str]:
        """Sign in with a wrong password.

        Returns:
            The status code and the problem code.
        """
        response = client.post(
            "/api/v1/auth/login",
            json={"username": name, "password": "not-the-password"},
        )
        return response.status_code, response.json()["code"]

    for number in range(5):
        assert try_name(f"nobody-{number}")[0] == 401
    assert try_name("nobody-5") == (429, "rate_limited")
    clock.advance(seconds=61)
    assert try_name("nobody-5")[0] == 401
