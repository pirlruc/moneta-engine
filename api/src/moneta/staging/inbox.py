"""Edit, skip, and reopen inbox rows. None of these register a line."""

from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session as DbSession

from moneta.models import ImportBatch, ImportRow
from moneta.staging.bodies import ProposalEdit, SkipBody
from moneta.staging.ledger import Verdict, close_batches
from moneta.staging.review import row_view
from moneta.staging.stage import proposal_digest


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

    Returns:
        The count, or a refusal.
    """
    rows: list[ImportRow] = []
    for row_id in body.row_ids:
        row = _pending(db, row_id)
        if isinstance(row, Verdict):
            return row
        rows.append(row)
    for row in rows:
        row.status = "skipped"
        row.skip_reason = body.reason
        row.decided_by = user_id
        row.decided_at = now
    close_batches(db, {row.batch_id for row in rows})
    return Verdict(200, None, {"status": "skipped", "count": len(rows)})


def reopen_row(db: DbSession, row_id: UUID) -> Verdict:
    """Return a skipped row to the inbox.

    Returns:
        The row, or a refusal.
    """
    row = db.get(ImportRow, row_id)
    if row is None:
        return Verdict(404, "not_found", {})
    if row.status != "skipped":
        return Verdict(409, "conflict", {})
    row.status = "pending"
    row.skip_reason = None
    row.decided_by = None
    row.decided_at = None
    batch = db.get(ImportBatch, row.batch_id)
    if batch is not None and batch.status == "done":
        batch.status = "open"
    return Verdict(200, None, row_view(row))


def _pending(db: DbSession, row_id: UUID) -> ImportRow | Verdict:
    """Load a row that is still awaiting a decision.

    Returns:
        The row, or a refusal.
    """
    row = db.get(ImportRow, row_id)
    if row is None:
        return Verdict(404, "not_found", {})
    if row.status != "pending":
        return Verdict(409, "conflict", {})
    return row
