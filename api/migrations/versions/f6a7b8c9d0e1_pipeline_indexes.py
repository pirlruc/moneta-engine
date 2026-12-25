"""Build the list, history, inbox, queue, and foreign key indexes without blocking writes.

Each index is dropped if it exists and then built concurrently, so a run that stopped in the
middle, and left an invalid index, can run again. Before the indexes, the inbox rows get their
value date in batches that commit, so that step can run again too.

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-12-25 03:02:00.000000
"""

from collections.abc import Sequence
from dataclasses import dataclass

from alembic import op
from sqlalchemy import text

revision: str = "f6a7b8c9d0e1"
down_revision: str | None = "e5f6a7b8c9d0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


@dataclass(frozen=True)
class _Index:
    """One index. A column that starts with a parenthesis or ends in DESC is SQL."""

    name: str
    table: str
    columns: tuple[str, ...]
    where: str | None = None
    unique: bool = False


_INDEXES = (
    _Index("ix_txn_value_date_id", "txn", ("value_date DESC", "id DESC")),
    _Index(
        "ix_txn_merchant_key_value_date_id",
        "txn",
        ("merchant_key", "value_date DESC", "id DESC"),
    ),
    _Index("ix_txn_batch_id", "txn", ("batch_id",)),
    _Index("ix_txn_statement_id", "txn", ("statement_id",)),
    _Index("ix_txn_link_to_txn_id", "txn_link", ("to_txn_id",)),
    _Index(
        "ix_import_row_pending_value_date_id",
        "import_row",
        ("value_date DESC", "id DESC"),
        where="status = 'pending'",
    ),
    _Index("ix_import_row_group_id", "import_row", ("group_id",), where="group_id IS NOT NULL"),
    _Index("ix_import_row_batch_id_row_no", "import_row", ("batch_id", "row_no")),
    _Index("ix_import_row_txn_id", "import_row", ("txn_id",)),
    _Index("ix_import_row_duplicate_of_txn_id", "import_row", ("duplicate_of_txn_id",)),
    _Index("ix_import_row_duplicate_of_row_id", "import_row", ("duplicate_of_row_id",)),
    _Index(
        "uq_import_batch_account_id_file_sha256_live",
        "import_batch",
        ("account_id", "file_sha256"),
        where="status <> 'reverted'",
        unique=True,
    ),
    _Index("ix_import_batch_created_at_id", "import_batch", ("created_at DESC", "id DESC")),
    _Index("uq_job_dedupe_key_queued", "job", ("dedupe_key",), "status = 'queued'", True),
    _Index("uq_model_run_active", "model_run", ("active",), "active", True),
    _Index("ix_allocation_tag_tag_id", "allocation_tag", ("tag_id",)),
    _Index("ix_statement_account_id", "statement", ("account_id",)),
    _Index("ix_statement_batch_id", "statement", ("batch_id",)),
    _Index("ix_statement_settlement_txn_id", "statement", ("settlement_txn_id",)),
    _Index("ix_cashback_entry_txn_id", "cashback_entry", ("txn_id",)),
    _Index("ix_cashback_entry_statement_id", "cashback_entry", ("statement_id",)),
    _Index(
        "ix_cashback_entry_program_id_entry_date", "cashback_entry", ("program_id", "entry_date")
    ),
    _Index("ix_reclassify_item_txn_id", "reclassify_item", ("txn_id",)),
    _Index("ix_rule_created_from_txn_id", "rule", ("created_from_txn_id",)),
    _Index("ix_session_user_id", "session", ("user_id",)),
    _Index("ix_session_expires_at", "session", ("expires_at",)),
    _Index("ix_audit_log_entity_entity_id", "audit_log", ("entity", "entity_id")),
)

_ONE_ACTIVE = (
    "UPDATE model_run SET active = false WHERE active AND id <> "
    "(SELECT id FROM model_run WHERE active ORDER BY trained_at DESC, id DESC LIMIT 1)"
)
# Outside a transaction, so each COMMIT keeps one batch.
_BACKFILL = r"""
DO $$
DECLARE
  done integer;
BEGIN
  LOOP
    UPDATE import_row SET value_date = (parsed ->> 'value_date')::date
    WHERE id IN (
      SELECT id FROM import_row
      WHERE value_date IS NULL AND parsed ->> 'value_date' ~ '^\d{4}-\d{2}-\d{2}$'
      LIMIT 5000
    );
    GET DIAGNOSTICS done = ROW_COUNT;
    EXIT WHEN done = 0;
    COMMIT;
  END LOOP;
END
$$
"""
_REPLACED = _Index("ix_txn_merchant_key", "txn", ("merchant_key",))


def upgrade() -> None:
    """Fill the value dates, build the indexes, then drop the one the history index replaces."""
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5s'")
        op.execute(_ONE_ACTIVE)
        op.execute(_BACKFILL)
        for index in _INDEXES:
            _rebuild(index)
        _drop(_REPLACED)
        op.execute("RESET lock_timeout")


def downgrade() -> None:
    """Restore the merchant index, then drop the new ones."""
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5s'")
        _rebuild(_REPLACED)
        for index in reversed(_INDEXES):
            _drop(index)
        op.execute("RESET lock_timeout")


def _rebuild(index: _Index) -> None:
    """Drop what an earlier attempt left, then build the index concurrently."""
    _drop(index)
    where = None if index.where is None else text(index.where)
    op.create_index(
        index.name,
        index.table,
        [text(column) if " " in column else column for column in index.columns],
        unique=index.unique,
        postgresql_where=where,
        postgresql_concurrently=True,
    )


def _drop(index: _Index) -> None:
    """Drop the index if it is there."""
    op.drop_index(index.name, table_name=index.table, if_exists=True, postgresql_concurrently=True)
