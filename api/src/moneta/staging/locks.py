"""Row locks of the inbox writers, and the order every writer takes locks in.

A writer that needs more than one of these takes them in this order, and never goes back to an
earlier one:

1. `account`
2. `import_batch`, by id
3. `txn`, by id
4. `setting`, by key
5. `job`, by dedupe key
6. `model_run`

The `import_batch` row owns the inbox rows of the batch, its confirmation groups, and its
status. The `txn` row owns a registered line. A writer of inbox state locks the batch first and
reads the rows after it, so a row it decides on cannot change before it commits. The job worker
claims its own job row before anything else and skips a claimed one, so that claim cannot wait.

`account` and `import_batch` are locked with `FOR NO KEY UPDATE`, which lets an insert that only
refers to the row go on.
"""

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.models import ImportBatch, ImportRow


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
