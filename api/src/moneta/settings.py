"""Process settings. Secrets stay empty until the environment supplies them."""

from ipaddress import IPv4Network, IPv6Network, ip_network
from typing import Annotated

from pydantic import BeforeValidator, Field
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def _networks(value: object) -> object:
    """Read a comma-separated list. A bare address is a network of one host.

    An item that is not an address, or a network with host bits set, is a `ValueError`.

    Returns:
        The networks. Another kind of value is left for the field to check.
    """
    if not isinstance(value, str):
        return value
    return tuple(ip_network(item.strip()) for item in value.split(",") if item.strip())


# NoDecode: the environment value is a plain list, not JSON.
_Proxies = Annotated[tuple[IPv4Network | IPv6Network, ...], NoDecode, BeforeValidator(_networks)]


class DatabaseSettings(BaseSettings):
    """What every command that opens the database must know. It has no default URL."""

    model_config = SettingsConfigDict(env_prefix="MONETA_", extra="ignore")

    database_url: Annotated[str, Field(validation_alias="DATABASE_URL", min_length=1)]


class Settings(DatabaseSettings):
    """What the process must know before it serves traffic."""

    session_secret: str = ""
    identifier_key: str = ""
    trusted_proxies: _Proxies = ()
    # Removed. It is read only so that startup can refuse it by name.
    trusted_proxy: str | None = None
    bind_host: str = "127.0.0.1"
    bootstrap: bool = False
    session_ttl_hours: int = 12
    cookie_secure: bool = True


def load_settings() -> Settings:
    """Read settings from the environment.

    Returns:
        The process settings. Empty secrets stay empty so startup can refuse them.
        A missing `DATABASE_URL` or an unreadable value is a validation error.
    """
    return Settings()
