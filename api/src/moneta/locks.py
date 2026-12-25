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
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.models import Account


def lock_account(db: DbSession, account_id: UUID) -> Account | None:
    """Lock one account until the transaction ends.

    The lock is `FOR NO KEY UPDATE`: two uploads wait for each other, and a row that only
    refers to the account can still be inserted.

    Returns:
        The account, or None when there is none.
    """
    stmt = select(Account).where(Account.id == account_id).with_for_update(key_share=True)
    return db.scalars(stmt).first()
