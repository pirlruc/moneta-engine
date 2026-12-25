"""Write the accepted preview. A second run skips lines already written."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.lease import hold
from moneta.ledger.outcome import Outcome
from moneta.ledger.parts import prepared, store
from moneta.models import Allocation, AuditLog, Job, ReclassifyItem, ReclassifyRun, Txn, TxnLink
from moneta.reading import uuid_of
from moneta.runs.parts import draft_of, parts_of

_KIND = "apply_reclassify_run"
_CHUNK = 500


def perform(db: DbSession, job: Job, now: datetime) -> None:
    """Replace the allocations of the accepted lines.

    A claimed job commits every 500 lines and checks its claim before each part, so a long
    apply holds its locks for a short time. Only the last part sets the run applied.

    Raises:
        ValueError: The payload or the stored parts cannot be applied.
    """
    if job.kind != _KIND:
        raise ValueError(job.kind)
    run_id = uuid_of(job.payload.get("run_id"))
    if run_id is None:
        raise ValueError(job.kind)
    run = db.get(ReclassifyRun, run_id)
    if run is None:
        raise ValueError(job.kind)
    _write_selected(db, job, run, now)
    run.status = "applied"
    run.applied_at = now


def _write_selected(db: DbSession, job: Job, run: ReclassifyRun, now: datetime) -> None:
    """Write each selected line that is not already applied, in parts."""
    selected = _ids(job.payload.get("txn_ids"))
    user_id = _user(job.payload, run)
    stmt = select(ReclassifyItem).where(
        ReclassifyItem.run_id == run.id,
        ReclassifyItem.applied.is_(False),
    )
    items = [item for item in db.scalars(stmt) if item.txn_id in selected]
    for index, item in enumerate(items):
        if index % _CHUNK == 0:
            _next_part(db, job, index)
        _write(db, run, item, user_id, now)


def _next_part(db: DbSession, job: Job, written: int) -> None:
    """Commit the finished part of a claimed job, and check the claim for the next one."""
    if job.claim_token is None:
        return
    if written:
        db.commit()
    hold(db, job)


def _write(
    db: DbSession,
    run: ReclassifyRun,
    item: ReclassifyItem,
    user_id: UUID,
    now: datetime,
) -> None:
    """Replace one line and re-derive a linked fee.

    Raises:
        ValueError: The line or its parts cannot be written.
    """
    txn = db.get(Txn, item.txn_id)
    if txn is None:
        raise ValueError(str(item.txn_id))
    drafts = [draft_of(part) for part in parts_of(item.after)]
    ready = prepared(db, txn.amount_minor, drafts)
    if isinstance(ready, Outcome):
        raise ValueError(ready.code or "invalid_body")
    store(db, txn.id, ready)
    _stamp(db, run, txn.id)
    txn.updated_at = now
    record_change(db, txn.id, user_id, run.id, "reclassify")
    item.applied = True
    _rederive(db, txn.id, now)


def _stamp(db: DbSession, run: ReclassifyRun, txn_id: UUID) -> None:
    """Remember which rule produced the new parts."""
    stmt = select(Allocation).where(Allocation.txn_id == txn_id)
    for row in db.scalars(stmt):
        row.rule_id = run.rule_id
        row.rule_version = run.rule_version


def _rederive(db: DbSession, parent_id: UUID, now: datetime) -> None:
    """Copy the parent's labels onto a linked conversion fee."""
    stmt = select(Allocation).where(Allocation.txn_id == parent_id).order_by(Allocation.position)
    first = db.scalars(stmt).first()
    if first is None:
        return
    links = select(TxnLink).where(TxnLink.from_txn_id == parent_id, TxnLink.link_type == "fx_fee")
    for link in db.scalars(links):
        _align(db, link.to_txn_id, first, now)


def _align(db: DbSession, txn_id: UUID, first: Allocation, now: datetime) -> None:
    """Point one fee line at the parent's labels."""
    stmt = select(Allocation).where(Allocation.txn_id == txn_id)
    for row in db.scalars(stmt):
        row.scope_id = first.scope_id
        row.category_id = first.category_id
        row.subcategory_id = first.subcategory_id
        row.source = "inherited"
    child = db.get(Txn, txn_id)
    if child is not None:
        child.updated_at = now


def record_change(db: DbSession, txn_id: UUID, user_id: UUID, run_id: UUID, action: str) -> None:
    """Record who applied or reverted a line. The diff names the run."""
    diff: dict[str, object] = {"run_id": str(run_id)}
    db.add(AuditLog(user_id=user_id, entity="txn", entity_id=txn_id, action=action, diff=diff))


def _user(payload: dict[str, object], run: ReclassifyRun) -> UUID:
    """Return the applying user, or the person who opened the preview.

    Returns:
        The user id.
    """
    found = uuid_of(payload.get("user_id"))
    if found is None:
        return run.created_by
    return found


def _ids(raw: object) -> set[UUID]:
    """Read the accepted transaction ids.

    Returns:
        The ids. A missing field selects nothing.
    """
    if not isinstance(raw, str) or not raw:
        return set()
    return {UUID(part) for part in raw.split(",")}
