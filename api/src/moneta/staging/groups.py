"""Rows of one confirmation group are decided together. The caller holds the batch lock."""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.models import ImportRow


def members_of(db: DbSession, row: ImportRow) -> list[ImportRow]:
    """Return the pending rows decided together with this one.

    Returns:
        The row alone when it has no confirmation group.
    """
    if row.group_id is None:
        return [row]
    stmt = select(ImportRow).where(
        ImportRow.group_id == row.group_id,
        ImportRow.status == "pending",
    )
    ordered = stmt.order_by(ImportRow.row_no).execution_options(populate_existing=True)
    return list(db.scalars(ordered))


def leaves_a_member(db: DbSession, rows: Sequence[ImportRow]) -> bool:
    """Return whether a pending member of a selected group was not selected.

    Returns:
        True when the selection must be refused.
    """
    chosen = {row.id for row in rows}
    return any(member.id not in chosen for row in rows for member in members_of(db, row))
