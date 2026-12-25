"""Startup refusals. These do not open a socket."""

import pytest

from moneta.auth.passwords import hash_password
from moneta.auth.startup import StartupRefusal, check_runtime
from moneta.settings import Settings, load_settings

_SECRET = "s" * 32


def _settings(
    *,
    session_secret: str = _SECRET,
    identifier_key: str = _SECRET,
    bootstrap: bool = False,
    bind_host: str = "127.0.0.1",
    trusted_proxies: str = "",
    cookie_secure: bool = True,
) -> Settings:
    """Build settings with both secrets present."""
    return Settings(
        database_url="postgresql+psycopg://unused",
        session_secret=session_secret,
        identifier_key=identifier_key,
        bootstrap=bootstrap,
        bind_host=bind_host,
        trusted_proxies=trusted_proxies,
        cookie_secure=cookie_secure,
    )


def test_missing_session_secret_is_refused() -> None:
    """A secret shorter than 32 bytes never reaches the socket."""
    with pytest.raises(StartupRefusal) as caught:
        check_runtime(_settings(session_secret="x" * 8), user_count=1)
    assert caught.value.code == "missing_session_secret"


def test_missing_identifier_key_is_refused() -> None:
    """The identifier key is required even though sign-in does not read it yet."""
    with pytest.raises(StartupRefusal) as caught:
        check_runtime(_settings(identifier_key=""), user_count=1)
    assert caught.value.code == "missing_identifier_key"


def test_an_empty_household_is_refused_without_bootstrap() -> None:
    """There is no public registration, so zero users means stop."""
    with pytest.raises(StartupRefusal) as caught:
        check_runtime(_settings(), user_count=0)
    assert caught.value.code == "no_user"


def test_bootstrap_allows_an_empty_household() -> None:
    """Bootstrap is the only way to start before the first user exists."""
    check_runtime(_settings(bootstrap=True), user_count=0)


def _refusal(settings: Settings) -> str:
    """Return the code that startup refuses these settings with."""
    with pytest.raises(StartupRefusal) as caught:
        check_runtime(settings, user_count=1)
    return caught.value.code


def test_a_public_bind_without_a_trusted_proxy_is_refused() -> None:
    """Plain HTTP on a non-loopback address is refused."""
    assert _refusal(_settings(bind_host="192.0.2.8")) == "plaintext_bind"


def test_a_public_bind_is_allowed_behind_a_listed_proxy() -> None:
    """The list alone says that a proxy terminates TLS."""
    check_runtime(_settings(bind_host="192.0.2.8", trusted_proxies="10.0.0.1"), user_count=1)


@pytest.mark.parametrize("bind_host", ["127.0.0.1", "192.0.2.8"])
@pytest.mark.parametrize("network", ["0.0.0.0/0", "::/0", "10.0.0.1,0.0.0.0/0"])
def test_a_list_that_trusts_everyone_is_refused(bind_host: str, network: str) -> None:
    """With every peer trusted, any client names its own address."""
    settings = _settings(bind_host=bind_host, trusted_proxies=network)
    assert _refusal(settings) == "trusted_proxies_open"


def test_a_public_bind_needs_secure_cookies() -> None:
    """A cookie without the Secure flag would travel in clear text."""
    settings = _settings(bind_host="192.0.2.8", trusted_proxies="10.0.0.1", cookie_secure=False)
    assert _refusal(settings) == "insecure_cookies"
    check_runtime(_settings(cookie_secure=False), user_count=1)


@pytest.mark.parametrize("value", ["true", "false", ""])
def test_the_old_proxy_setting_is_refused_by_name(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    """An operator who still sets it is told what replaces it."""
    monkeypatch.setenv("MONETA_TRUSTED_PROXY", value)
    with pytest.raises(StartupRefusal, match="MONETA_TRUSTED_PROXIES") as caught:
        check_runtime(_settings(), user_count=1)
    assert caught.value.code == "trusted_proxy_removed"


def test_load_settings_reads_the_session_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    """The MONETA_ prefix maps onto the settings fields."""
    monkeypatch.setenv("MONETA_SESSION_SECRET", _SECRET)
    monkeypatch.setenv("MONETA_IDENTIFIER_KEY", _SECRET)
    monkeypatch.setenv("MONETA_TRUSTED_PROXIES", "172.20.0.5")
    loaded = load_settings()
    assert loaded.session_secret == _SECRET
    assert str(loaded.trusted_proxies[0]) == "172.20.0.5/32"


def test_a_short_password_is_rejected() -> None:
    """Argon2 is never asked to hash a short password."""
    with pytest.raises(ValueError, match="password_too_short"):
        hash_password("too-short")
