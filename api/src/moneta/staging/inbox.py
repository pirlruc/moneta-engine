"""Edit, skip, and reopen inbox rows. None of these register a line."""

from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session as DbSession

from moneta.locks import lock_rows
from moneta.models import ImportBatch, ImportRow
from moneta.pipeline.document import proposal_digest
from moneta.staging.bodies import ProposalEdit, SkipBody
from moneta.staging.groups import leaves_a_member
from moneta.staging.ledger import Verdict, close_batches
from moneta.staging.review import row_view


def edit_row(db: DbSession, row_id: UUID, body: ProposalEdit) -> Verdict:
    """Replace the proposal and recompute its hash.

    Returns:
        The updated row, or a refusal.
    """
    row = _pending(db, row_id)
    if isinstance(row, Verdict):
        return row
    parts = [part.model_dump(mode="json") for part in body.allocations]
    digest = proposal_digest(parts)
    stored = dict(row.proposal or {})
    stored["allocations"] = parts
    stored["hash"] = digest.hex()
    stored["source"] = "manual"
    stored["default_scope"] = False
    row.proposal = stored
    row.proposal_hash = digest
    row.edited = True
    return Verdict(200, None, row_view(row))


def skip_rows(db: DbSession, body: SkipBody, user_id: UUID, now: datetime) -> Verdict:
    """Set pending rows aside. A skipped row is not registered.

    A confirmation group is skipped as a whole.

    Returns:
        The count, or a refusal.
    """
    rows = _selected(db, body.row_ids)
    if isinstance(rows, Verdict):
        return rows
    if leaves_a_member(db, rows):
        return Verdict(422, "group_incomplete", {})
    for row in rows:
        row.status = "skipped"
        row.skip_reason = body.reason
        row.decided_by = user_id
        row.decided_at = now
    close_batches(db, {row.batch_id for row in rows}, now)
    return Verdict(200, None, {"status": "skipped", "count": len(rows)})


def reopen_row(db: DbSession, row_id: UUID, user_id: UUID, now: datetime) -> Verdict:
    """Return a skipped row to the inbox.

    A pending row that names who decided about it is one a person reopened.

    Returns:
        The row, or a refusal.
    """
    row = lock_rows(db, [row_id]).get(row_id)
    if row is None:
        return Verdict(404, "not_found", {})
    if row.status != "skipped":
        return Verdict(409, "conflict", {})
    row.status = "pending"
    row.skip_reason = None
    row.decided_by = user_id
    row.decided_at = now
    batch = db.get(ImportBatch, row.batch_id)
    if batch is not None and batch.status == "done":
        batch.status = "open"
        batch.done_at = None
    return Verdict(200, None, row_view(row))


def _pending(db: DbSession, row_id: UUID) -> ImportRow | Verdict:
    """Lock and load a row that is still awaiting a decision.

    Returns:
        The row, or a refusal.
    """
    return _awaiting(lock_rows(db, [row_id]).get(row_id))


def _selected(db: DbSession, row_ids: list[UUID]) -> list[ImportRow] | Verdict:
    """Lock and load a selection of rows that are all awaiting a decision.

    Returns:
        The rows, or the first refusal.
    """
    locked = lock_rows(db, row_ids)
    rows: list[ImportRow] = []
    for row_id in row_ids:
        row = _awaiting(locked.get(row_id))
        if isinstance(row, Verdict):
            return row
        rows.append(row)
    return rows


def _awaiting(row: ImportRow | None) -> ImportRow | Verdict:
    """Refuse a row that is gone or already decided.

    Returns:
        The row, or a refusal.
    """
    if row is None:
        return Verdict(404, "not_found", {})
    if row.status != "pending":
        return Verdict(409, "conflict", {})
    return row
