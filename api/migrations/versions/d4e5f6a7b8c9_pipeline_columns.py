"""Add the columns of the pipeline and the worker.

Every column is nullable and has no default, so 0.1.0 runs against this schema. The foreign key
is not validated here; the next revision does that under a lock that lets writes continue.

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-25 03:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d4e5f6a7b8c9"
down_revision: str | None = "c3d4e5f6a7b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KEY = "fk_legacy_overlap_claimed_txn_id_txn"
_COLUMNS = (
    ("import_row", "explanation", postgresql.JSONB()),
    ("import_row", "value_date", sa.Date()),
    ("job", "dedupe_key", sa.Text()),
    ("job", "claim_token", sa.Uuid()),
    ("job", "finished_at", sa.DateTime(timezone=True)),
    ("account", "settlement_merchant_key", sa.Text()),
    ("legacy_overlap", "claimed_txn_id", sa.Uuid()),
)


def upgrade() -> None:
    """Add the columns and the unvalidated foreign key."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    for table, name, kind in _COLUMNS:
        op.add_column(table, sa.Column(name, kind, nullable=True))
    op.create_foreign_key(
        _KEY,
        "legacy_overlap",
        "txn",
        ["claimed_txn_id"],
        ["id"],
        ondelete="SET NULL",
        postgresql_not_valid=True,
    )


def downgrade() -> None:
    """Drop the columns. A claimed overlap row goes too, because 0.1.0 deletes it at confirm."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute("DELETE FROM legacy_overlap WHERE claimed_txn_id IS NOT NULL")
    op.drop_constraint(_KEY, "legacy_overlap", type_="foreignkey")
    for table, name, _kind in reversed(_COLUMNS):
        op.drop_column(table, name)
