"""Read reclassify previews. Reading does not change a line."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.http import next_cursor
from moneta.ledger.outcome import Outcome
from moneta.models import ReclassifyItem, ReclassifyRun
from moneta.runs.preview import view_of


def list_runs(db: DbSession, cursor: UUID | None, limit: int) -> Outcome:
    """Return one page of previews.

    Returns:
        The page.
    """
    stmt = select(ReclassifyRun).order_by(ReclassifyRun.id)
    if cursor is not None:
        stmt = stmt.where(ReclassifyRun.id > cursor)
    rows = list(db.scalars(stmt.limit(limit + 1)))
    kept, nxt = next_cursor([row.id for row in rows], limit)
    items = [view_of(row) for row in rows[: len(kept)]]
    body: dict[str, object] = {"items": items, "next_cursor": nxt}
    return Outcome(200, None, body)


def read_run(db: DbSession, run_id: UUID) -> Outcome:
    """Return one preview.

    Returns:
        The preview, or a refusal.
    """
    run = db.get(ReclassifyRun, run_id)
    if run is None:
        return Outcome(404, "not_found", {})
    return Outcome(200, None, view_of(run))


def read_items(
    db: DbSession,
    run_id: UUID,
    cursor: UUID | None,
    limit: int,
    *,
    scope_only: bool,
) -> Outcome:
    """Return one page of previewed lines.

    Returns:
        The page, or a refusal when the preview is missing.
    """
    if db.get(ReclassifyRun, run_id) is None:
        return Outcome(404, "not_found", {})
    stmt = select(ReclassifyItem).where(ReclassifyItem.run_id == run_id)
    if cursor is not None:
        stmt = stmt.where(ReclassifyItem.txn_id > cursor)
    rows = list(db.scalars(stmt.order_by(ReclassifyItem.txn_id).limit(limit + 1)))
    shown = [row for row in rows if _visible(row, scope_only)]
    kept, nxt = next_cursor([row.txn_id for row in shown], limit)
    items = [_item(row) for row in shown[: len(kept)]]
    body: dict[str, object] = {"items": items, "next_cursor": nxt}
    return Outcome(200, None, body)


def _visible(row: ReclassifyItem, scope_only: bool) -> bool:
    """Return whether the item belongs on this page."""
    if not scope_only:
        return True
    return row.after.get("scope_change") is True


def _item(row: ReclassifyItem) -> dict[str, object]:
    """Copy one previewed line.

    Returns:
        The item.
    """
    body: dict[str, object] = {}
    body["txn_id"] = str(row.txn_id)
    body["before"] = row.before
    body["after"] = row.after
    body["applied"] = row.applied
    body["scope_change"] = row.after.get("scope_change") is True
    return body
