"""Take back an imported file: its rows, its lines, and what only they supported."""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, Select, and_, delete, func, or_, select, update
from sqlalchemy.orm import Session as DbSession

from moneta.locks import lock_account, lock_batches, lock_txns
from moneta.models import (
    Allocation,
    CashbackEntry,
    ImportBatch,
    ImportRow,
    ReclassifyItem,
    Rule,
    Statement,
    Txn,
    TxnLink,
)
from moneta.staging.reopen import reopen_duplicates


@dataclass(frozen=True)
class Reverted:
    """What a revert did outside the file it removed."""

    unlinked: int = 0
    reopened: int = 0


def revert_batch(db: DbSession, batch_id: UUID, *, force: bool, now: datetime) -> Reverted | str:
    """Discard the inbox rows and this batch's registered lines.

    A statement of the file goes with it. A statement that one of its lines settled is open
    again. A row of another file that was skipped as a duplicate of one of them returns to the
    inbox, unless a person decided the skip.

    Returns:
        What changed elsewhere, or `missing`, or `edited` when a registered line changed after
        confirmation and `force` is not set.
    """
    batch = _locked(db, batch_id)
    if batch is None:
        return "missing"
    if batch.status == "reverted":
        return Reverted()
    lines = list(lock_txns(db, db.scalars(_lines(batch_id)).all(), delete=True))
    if not force and _edited(db, batch_id):
        return "edited"
    skipped = _release(db, batch_id)
    unlinked = _remove(db, batch_id, lines)
    batch.status = "reverted"
    batch.reverted_at = now
    return Reverted(unlinked, reopen_duplicates(db, batch.account_id, skipped))


def _locked(db: DbSession, batch_id: UUID) -> ImportBatch | None:
    """Lock the account, then this batch and every batch whose rows point at it.

    Returns:
        The batch, or None when there is none.
    """
    found = db.get(ImportBatch, batch_id)
    if found is None:
        return None
    lock_account(db, found.account_id)
    pointing = db.scalars(select(ImportRow.batch_id).where(_points_at(batch_id)))
    return lock_batches(db, {batch_id, *pointing})[batch_id]


def _lines(batch_id: UUID) -> Select[UUID]:
    """Select the registered lines of a batch, cash mirrors included.

    Returns:
        The query of their ids.
    """
    return select(Txn.id).where(Txn.batch_id == batch_id)


def _points_at(batch_id: UUID) -> ColumnElement[bool]:
    """Match the rows of other batches that call a row or line of this one their duplicate.

    Returns:
        The condition.
    """
    rows = select(ImportRow.id).where(ImportRow.batch_id == batch_id)
    return and_(
        ImportRow.batch_id != batch_id,
        or_(
            ImportRow.duplicate_of_txn_id.in_(_lines(batch_id)),
            ImportRow.duplicate_of_row_id.in_(rows),
        ),
    )


def _release(db: DbSession, batch_id: UUID) -> list[ImportRow]:
    """Clear the pointers of other batches at this one.

    Returns:
        The rows that were skipped without a person, to be judged again.
    """
    stmt = select(ImportRow).where(_points_at(batch_id))
    rows = list(db.scalars(stmt.execution_options(populate_existing=True)))
    for row in rows:
        row.duplicate_of_txn_id = None
        row.duplicate_of_row_id = None
    db.flush()
    return [row for row in rows if row.status == "skipped" and row.decided_by is None]


def _remove(db: DbSession, batch_id: UUID, lines: Collection[UUID]) -> int:
    """Delete the rows and lines of a batch after letting go of everything that names them.

    Returns:
        How many links to a line of another file were removed.
    """
    db.execute(
        update(Rule).where(Rule.created_from_txn_id.in_(lines)).values(created_from_txn_id=None)
    )
    db.execute(delete(ReclassifyItem).where(ReclassifyItem.txn_id.in_(lines)))
    _remove_statements(db, batch_id, lines)
    db.execute(delete(ImportRow).where(ImportRow.batch_id == batch_id))
    unlinked = _unlink(db, lines)
    db.execute(delete(Allocation).where(Allocation.txn_id.in_(lines)))
    db.execute(delete(Txn).where(Txn.id.in_(lines)))
    return unlinked


def _remove_statements(db: DbSession, batch_id: UUID, lines: Collection[UUID]) -> None:
    """Reopen the statements these lines settled, and delete the file's own statement."""
    own = select(Statement.id).where(Statement.batch_id == batch_id)
    settled = update(Statement).where(Statement.settlement_txn_id.in_(lines))
    db.execute(settled.values(settlement_txn_id=None, reconciled=False))
    supported = or_(CashbackEntry.txn_id.in_(lines), CashbackEntry.statement_id.in_(own))
    db.execute(delete(CashbackEntry).where(supported))
    db.execute(update(Txn).where(Txn.statement_id.in_(own)).values(statement_id=None))
    db.execute(delete(Statement).where(Statement.batch_id == batch_id))


def _unlink(db: DbSession, lines: Collection[UUID]) -> int:
    """Delete the links of these lines.

    Returns:
        How many of them had the other end in another file.
    """
    source = TxnLink.from_txn_id.in_(lines)
    target = TxnLink.to_txn_id.in_(lines)
    outside = (
        select(func.count()).select_from(TxnLink).where(or_(source, target), ~and_(source, target))
    )
    counted = int(db.scalar(outside) or 0)
    db.execute(delete(TxnLink).where(or_(source, target)))
    return counted


def _edited(db: DbSession, batch_id: UUID) -> bool:
    """Return whether a registered line of this batch changed after confirmation.

    Returns:
        True when revert must refuse.
    """
    stmt = (
        select(func.count())
        .select_from(Txn)
        .where(
            Txn.batch_id == batch_id,
            Txn.updated_at > Txn.confirmed_at,
            # Lines registered by 0.1.0 took `updated_at` from the database clock.
            Txn.updated_at != Txn.created_at,
        )
    )
    return int(db.scalar(stmt) or 0) > 0
