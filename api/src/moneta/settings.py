"""Process settings. Secrets stay empty until the environment supplies them."""

from typing import Annotated

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class DatabaseSettings(BaseSettings):
    """What every command that opens the database must know. It has no default URL."""

    model_config = SettingsConfigDict(env_prefix="MONETA_", extra="ignore")

    database_url: Annotated[str, Field(validation_alias="DATABASE_URL", min_length=1)]


class Settings(DatabaseSettings):
    """What the process must know before it serves traffic."""

    session_secret: str = ""
    identifier_key: str = ""
    trusted_proxy: bool = False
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
