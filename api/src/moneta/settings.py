"""Process settings. Secrets stay empty until the environment supplies them."""

from typing import Annotated

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_LOCAL = "postgresql+psycopg://moneta:moneta@localhost:54329/moneta"


class Settings(BaseSettings):
    """What the process must know before it serves traffic."""

    model_config = SettingsConfigDict(env_prefix="MONETA_", extra="ignore")

    database_url: Annotated[str, Field(validation_alias="DATABASE_URL")] = _LOCAL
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
    """
    return Settings()
