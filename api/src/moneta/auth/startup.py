"""Refusals that happen before the process accepts traffic."""

from moneta.settings import Settings

_LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost"})
_SECRET_BYTES = 32


class StartupRefusal(Exception):
    """The process must not serve. `code` is the stable reason."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}. {detail}" if detail else code)
        self.code = code


def _secret_ok(value: str) -> bool:
    """Return whether a secret is present and at least 32 bytes."""
    return len(value.encode()) >= _SECRET_BYTES


def check_runtime(settings: Settings, *, user_count: int) -> None:
    """Refuse a process that would serve without a secret, a user, or TLS.

    Raises:
        StartupRefusal: A required condition is missing.
    """
    if not _secret_ok(settings.session_secret):
        raise StartupRefusal("missing_session_secret")
    if not _secret_ok(settings.identifier_key):
        raise StartupRefusal("missing_identifier_key")
    if user_count < 1 and not settings.bootstrap:
        raise StartupRefusal("no_user")
    _check_edge(settings)


def _check_edge(settings: Settings) -> None:
    """Refuse a proxy list or a bind that would let a client be anyone.

    Raises:
        StartupRefusal: The old setting is present, the list trusts everyone, or a bind that
            others can reach has no proxy or no secure cookies.
    """
    if settings.trusted_proxy is not None:
        raise StartupRefusal(
            "trusted_proxy_removed",
            "Remove MONETA_TRUSTED_PROXY. Set MONETA_TRUSTED_PROXIES to the proxy addresses.",
        )
    if any(network.prefixlen == 0 for network in settings.trusted_proxies):
        raise StartupRefusal("trusted_proxies_open")
    if settings.bind_host in _LOOPBACK:
        return
    if not settings.trusted_proxies:
        raise StartupRefusal("plaintext_bind")
    if not settings.cookie_secure:
        raise StartupRefusal("insecure_cookies")
