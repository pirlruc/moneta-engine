"""The ledger schema matches the models, and a split must sum to the line."""

import os
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from moneta.db import database_url

_ROOT = Path(__file__).resolve().parents[2]


def _reachable(host: str) -> bool:
    try:
        with psycopg.connect(
            f"postgresql://moneta:moneta@{host}:54329/moneta",
            connect_timeout=2,
        ):
            return True
    except psycopg.OperationalError:
        return False


def _url() -> str:
    configured = os.environ.get("DATABASE_URL")
    if configured:
        return configured
    for host in ("localhost", "host.docker.internal"):
        if _reachable(host):
            return f"postgresql+psycopg://moneta:moneta@{host}:54329/moneta"
    message = "the test database is not accepting connections on port 54329"
    raise RuntimeError(message)


def _config(url: str) -> Config:
    os.environ["DATABASE_URL"] = url
    cfg = Config(str(_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def test_database_url_defaults_without_an_override(monkeypatch: pytest.MonkeyPatch) -> None:
    """The helper names the local test database when nothing is configured."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert database_url().endswith("@localhost:54329/moneta")
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://example/moneta")
    assert database_url() == "postgresql+psycopg://example/moneta"


def test_upgrade_matches_the_models_and_the_sum_is_enforced() -> None:
    """Alembic check is clean, and a deferred trigger rejects a split that does not sum."""
    url = _url()
    cfg = _config(url)
    command.upgrade(cfg, "head")
    command.check(cfg)
    engine = create_engine(url)
    with engine.begin() as conn:
        user_id = conn.execute(
            text(
                "INSERT INTO app_user (username, display_name, password_hash) "
                "VALUES ('schema-test', 'Schema Test', 'x') RETURNING id"
            )
        ).scalar_one()
        scope_id = conn.execute(text("SELECT id FROM scope WHERE code = 'joint'")).scalar_one()
        category_id = conn.execute(text("SELECT id FROM category WHERE code = 'casa'")).scalar_one()
        account_id = conn.execute(
            text(
                "INSERT INTO account (name, kind, institution, currency) "
                "VALUES ('Test', 'checking', 'test', 'EUR') RETURNING id"
            )
        ).scalar_one()
        txn_id = conn.execute(
            text(
                "INSERT INTO txn (account_id, booking_date, value_date, description_raw, "
                "description_norm, merchant_key, txn_type, amount_minor, currency, fingerprint, "
                "occurrence, confirmed_by, confirmed_at) VALUES ("
                ":account_id, DATE '2026-01-02', DATE '2026-01-02', 'LOJA', 'loja', 'loja', "
                "'purchase', -1000, 'EUR', decode('01', 'hex'), 1, :user_id, now()) RETURNING id"
            ),
            {"account_id": account_id, "user_id": user_id},
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO allocation (txn_id, position, amount_minor, scope_id, category_id, "
                "source) VALUES (:txn_id, 1, -400, :scope_id, :category_id, 'manual'), "
                "(:txn_id, 2, -600, :scope_id, :category_id, 'manual')"
            ),
            {"txn_id": txn_id, "scope_id": scope_id, "category_id": category_id},
        )
        version = conn.execute(
            text("SELECT value FROM setting WHERE key = 'ruleset_version'")
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO rule (name, priority, match, action, origin, created_by, updated_by) "
                "VALUES ('schema test', 1, '{}'::jsonb, "
                '\'{"type": "tag", "tags": ["x"]}\'::jsonb, \'manual\', :user_id, :user_id)'
            ),
            {"user_id": user_id},
        )
        bumped = conn.execute(
            text("SELECT value FROM setting WHERE key = 'ruleset_version'")
        ).scalar_one()
    assert bumped == version + 1
    with engine.connect() as conn, pytest.raises(IntegrityError):
        txn = conn.begin()
        conn.execute(
            text("UPDATE allocation SET amount_minor = -1 WHERE txn_id = :txn_id AND position = 1"),
            {"txn_id": txn_id},
        )
        txn.commit()
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM rule WHERE name = 'schema test'"))
        conn.execute(text("DELETE FROM allocation WHERE txn_id = :txn_id"), {"txn_id": txn_id})
        conn.execute(text("DELETE FROM txn WHERE id = :txn_id"), {"txn_id": txn_id})
        conn.execute(text("DELETE FROM account WHERE id = :account_id"), {"account_id": account_id})
        conn.execute(text("DELETE FROM app_user WHERE id = :user_id"), {"user_id": user_id})
    engine.dispose()
