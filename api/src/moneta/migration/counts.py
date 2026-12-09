"""Counts printed after a legacy apply, and the fingerprint already stored."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.models import Txn


@dataclass(frozen=True)
class ApplyCounts:
    """How many lines were registered, staged, skipped, or left unlinked."""

    registered: int
    overlap: int
    skipped: int
    unlinked: int = 0


def line_exists(db: DbSession, account_id: UUID, digest: bytes, rank: int) -> bool:
    """Return whether this fingerprint and occurrence are already registered.

    Returns:
        True when that line exists.
    """
    stmt = select(Txn.id).where(
        Txn.account_id == account_id,
        Txn.fingerprint == digest,
        Txn.occurrence == rank,
    )
    return db.scalars(stmt).first() is not None
