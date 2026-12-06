"""Fixtures shared by the auth tests."""

import os
from pathlib import Path

import pytest

pytest_plugins = ["auth_support"]

_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    """Apply the ledger migrations once. A fresh CI database has no tables."""
    from alembic import command
    from alembic.config import Config

    from auth_support import database_url

    try:
        url = database_url()
    except RuntimeError:
        return
    os.environ.setdefault("DATABASE_URL", url)
    cfg = Config(str(_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")
