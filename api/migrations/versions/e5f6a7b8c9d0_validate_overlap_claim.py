"""Validate the foreign key of the overlap claim while writes continue.

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-25 03:01:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "e5f6a7b8c9d0"
down_revision: str | None = "d4e5f6a7b8c9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Check the rows against the key."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute(
        "ALTER TABLE legacy_overlap VALIDATE CONSTRAINT fk_legacy_overlap_claimed_txn_id_txn"
    )


def downgrade() -> None:
    """Do nothing: a validated key needs no undo, and the previous revision drops it."""
