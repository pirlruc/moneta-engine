"""Row locks, and the one order in which a transaction may take them.

1. `account`, `FOR NO KEY UPDATE`: an upload holds it while it compares a file and stages it.
2. `import_batch`, by id.
3. `txn`, by id.
4. `setting`, by key.
5. `job`, by dedupe key.
6. `model_run`.

A transaction may skip a step. It never goes back to an earlier one.

Sign-in locks are apart: `app_user`, then its `session` rows. No transaction holds one of
these together with one of the above.

The `import_batch` row owns the inbox rows of the batch, its confirmation groups, and its
status. The `txn` row owns a registered line. A writer of inbox state locks the batch first and
reads the rows after it, so a row it decides on cannot change before it commits. The job worker
claims its own job row before anything else and skips a claimed one, so that claim cannot wait.

A batch is locked with `FOR NO KEY UPDATE`, like an account, which lets an insert that only
refers to the row go on.
"""

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.models import Account, ImportBatch, ImportRow, Txn


def lock_account(db: DbSession, account_id: UUID) -> Account | None:
    """Lock one account until the transaction ends.

    The lock is `FOR NO KEY UPDATE`: two uploads wait for each other, and a row that only
    refers to the account can still be inserted.

    Returns:
        The account, or None when there is none.
    """
    stmt = select(Account).where(Account.id == account_id).with_for_update(key_share=True)
    return db.scalars(stmt).first()


def lock_batches(db: DbSession, batch_ids: Collection[UUID]) -> dict[UUID, ImportBatch]:
    """Lock these batches until the transaction ends, and read them again.

    Returns:
        The batches that exist, by id.
    """
    stmt = (
        select(ImportBatch)
        .where(ImportBatch.id.in_(batch_ids))
        .order_by(ImportBatch.id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    return {batch.id: batch for batch in db.scalars(stmt)}


def lock_rows(db: DbSession, row_ids: Collection[UUID]) -> dict[UUID, ImportRow]:
    """Lock the batches of these rows, then read the rows.

    A row never moves to another batch, and the members of a confirmation group share one.

    Returns:
        The rows that still exist, by id.
    """
    batches = db.scalars(select(ImportRow.batch_id).where(ImportRow.id.in_(row_ids)))
    lock_batches(db, set(batches))
    stmt = (
        select(ImportRow).where(ImportRow.id.in_(row_ids)).execution_options(populate_existing=True)
    )
    return {row.id: row for row in db.scalars(stmt)}


def lock_txns(db: DbSession, txn_ids: Collection[UUID], *, delete: bool = False) -> dict[UUID, Txn]:
    """Lock these registered lines, in id order, and read them again.

    Args:
        db: The session that will hold the locks.
        txn_ids: The lines. One that does not exist is left out of the result.
        delete: Lock strongly enough to remove the lines.

    Returns:
        The lines that exist, by id.
    """
    stmt = (
        select(Txn)
        .where(Txn.id.in_(txn_ids))
        .order_by(Txn.id)
        .with_for_update(key_share=not delete)
        .execution_options(populate_existing=True)
    )
    return {txn.id: txn for txn in db.scalars(stmt)}
