"""Restore a preview. A line edited after the apply is left alone."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.ledger.outcome import Outcome
from moneta.ledger.parts import prepared, store
from moneta.models import ReclassifyItem, ReclassifyRun, Txn
from moneta.rules.actor import Actor
from moneta.runs.parts import draft_of, parts_of, same, snapshot
from moneta.runs.perform import record_change


def revert_run(db: DbSession, actor: Actor, run_id: UUID) -> Outcome:
    """Put back the previewed lines that nobody has edited since.

    Returns:
        How many lines were restored, and how many were left.
    """
    run = db.get(ReclassifyRun, run_id)
    if run is None:
        return Outcome(404, "not_found", {})
    if run.status != "applied":
        return Outcome(409, "preview_stale", {})
    restored, skipped = _each(db, run, actor)
    run.status = "reverted"
    run.reverted_at = actor.now
    body: dict[str, object] = {"reverted": restored, "skipped_modified": skipped}
    return Outcome(200, None, body)


def _each(db: DbSession, run: ReclassifyRun, actor: Actor) -> tuple[int, int]:
    """Restore every item that still matches the applied parts.

    Returns:
        The restored count and the skipped count.
    """
    restored = 0
    skipped = 0
    stmt = select(ReclassifyItem).where(ReclassifyItem.run_id == run.id)
    for item in db.scalars(stmt):
        if _restore(db, run, item, actor):
            restored += 1
        else:
            skipped += 1
    return restored, skipped


def _restore(db: DbSession, run: ReclassifyRun, item: ReclassifyItem, actor: Actor) -> bool:
    """Restore one line when it still equals the applied parts.

    Returns:
        True when the line was restored.
    """
    if not item.applied:
        return False
    current = snapshot(db, item.txn_id)
    if not same(current, parts_of(item.after)):
        return False
    _put(db, item.txn_id, parts_of(item.before), actor.now)
    record_change(db, item.txn_id, actor.user_id, run.id, "reclassify_revert")
    item.applied = False
    return True


def _put(db: DbSession, txn_id: UUID, parts: list[dict[str, object]], now: datetime) -> None:
    """Replace one line with the stored parts.

    Raises:
        ValueError: The stored parts no longer resolve.
    """
    txn = db.get(Txn, txn_id)
    if txn is None:
        raise ValueError(str(txn_id))
    ready = prepared(db, txn.amount_minor, [draft_of(part) for part in parts])
    if isinstance(ready, Outcome):
        raise ValueError(ready.code or "invalid_body")
    store(db, txn.id, ready)
    txn.updated_at = now
