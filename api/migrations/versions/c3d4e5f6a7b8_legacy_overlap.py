"""Stage workbook rows that fall after the cut-over.

Revision ID: c3d4e5f6a7b8
Revises: a1b2c3d4e5f6
Create Date: 2026-12-09 07:10:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c3d4e5f6a7b8"
down_revision: str | None = "a1b2c3d4e5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Apply the revision."""
    op.create_table(
        "legacy_overlap",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("value_date", sa.Date(), nullable=False),
        sa.Column("description_norm", sa.Text(), nullable=False),
        sa.Column("amount_minor", sa.BigInteger(), nullable=False),
        sa.Column("legacy_category", sa.Text(), nullable=False),
        sa.Column("legacy_label", sa.Text(), nullable=True),
        sa.Column("scope_label", sa.Text(), nullable=False),
        sa.Column("row_no", sa.Integer(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "source in ('conta', 'levantamento', 'cartao')",
            name=op.f("ck_legacy_overlap_source"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_legacy_overlap")),
    )
    op.create_index(
        "ix_legacy_overlap_value_date_description_norm",
        "legacy_overlap",
        ["value_date", "description_norm"],
    )


def downgrade() -> None:
    """Revert the revision."""
    op.drop_index(
        "ix_legacy_overlap_value_date_description_norm",
        table_name="legacy_overlap",
    )
    op.drop_table("legacy_overlap")
