"""Shared metadata for the ledger schema."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, MetaData, Uuid, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

metadata = MetaData(
    naming_convention={
        "ix": "ix_%(column_0_label)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    }
)


class Base(DeclarativeBase):
    """Declarative base. Production schema comes from Alembic, not create_all."""

    metadata = metadata


def uuid_pk() -> Mapped[UUID]:
    """Primary key filled by the database.

    Returns:
        A UUID column with `gen_random_uuid()`.
    """
    return mapped_column(Uuid, primary_key=True, server_default=text("gen_random_uuid()"))


def timestamp_now() -> Mapped[datetime]:
    """A timezone-aware timestamp defaulting to now.

    Returns:
        A `timestamptz` column.
    """
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
