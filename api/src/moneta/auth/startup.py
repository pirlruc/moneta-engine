"""Refusals that happen before the process accepts traffic."""

from moneta.settings import Settings

_LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost"})
_SECRET_BYTES = 32


class StartupRefusal(Exception):
    """The process must not serve. `code` is the stable reason."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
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
    if settings.bind_host not in _LOOPBACK and not settings.trusted_proxy:
        raise StartupRefusal("plaintext_bind")
