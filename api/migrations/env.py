"""Alembic environment. The URL comes from DATABASE_URL when it is set."""

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import Connection, engine_from_config, pool

from moneta.models import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata
_url = os.environ.get("DATABASE_URL")
if _url:
    # The config file reads `%` as interpolation, and a URL encodes reserved characters with it.
    config.set_main_option("sqlalchemy.url", _url.replace("%", "%%"))


def run_migrations_offline() -> None:
    """Emit SQL without opening a connection."""
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations on the caller's connection, or on the configured database.

    A connection passed in `config.attributes["connection"]` must not be in a transaction,
    because a concurrent index build commits.

    Raises:
        TypeError: The attribute holds something else than a connection.
    """
    given: object = config.attributes.get("connection")
    if isinstance(given, Connection):
        _run_on(given)
        return
    if given is not None:
        raise TypeError("the `connection` attribute must be a SQLAlchemy connection")
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        _run_on(connection)
    connectable.dispose()


def _run_on(connection: Connection) -> None:
    """Run each revision in its own transaction, so a lock ends with the revision that took it."""
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        transaction_per_migration=True,
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
