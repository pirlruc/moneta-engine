"""Let a reverted file be imported again.

The partial unique index of the previous revision already keeps one live batch for each file of an
account, so the full unique constraint can go.

The downgrade keeps every row. It changes the stored hash of each extra batch of one file, so that
the full constraint holds again.

Revision ID: a7b8c9d0e1f2
Revises: f6a7b8c9d0e1
Create Date: 2026-12-25 03:03:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "a7b8c9d0e1f2"
down_revision: str | None = "f6a7b8c9d0e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NAME = "uq_import_batch_account_id"
_REHASH = """
UPDATE import_batch SET file_sha256 = sha256(file_sha256 || uuid_send(id))
WHERE id IN (
  SELECT id FROM (
    SELECT id, row_number() OVER (
      PARTITION BY account_id, file_sha256
      ORDER BY (status = 'reverted'), created_at DESC, id DESC
    ) AS place
    FROM import_batch
  ) AS ranked
  WHERE place > 1
)
"""


def upgrade() -> None:
    """Drop the full unique constraint."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.drop_constraint(_NAME, "import_batch", type_="unique")


def downgrade() -> None:
    """Restore the full unique constraint without removing a batch."""
    with op.get_context().autocommit_block():
        op.execute("SET lock_timeout = '5s'")
        op.execute(_REHASH)
        op.drop_index(
            _NAME, table_name="import_batch", if_exists=True, postgresql_concurrently=True
        )
        op.create_index(
            _NAME,
            "import_batch",
            ["account_id", "file_sha256"],
            unique=True,
            postgresql_concurrently=True,
        )
        op.execute("RESET lock_timeout")
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute(f"ALTER TABLE import_batch ADD CONSTRAINT {_NAME} UNIQUE USING INDEX {_NAME}")
