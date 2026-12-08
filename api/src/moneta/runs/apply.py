"""Accept a preview and queue the write. The write itself is the job."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.queue import enqueue
from moneta.ledger.attest import accept
from moneta.ledger.codes import scope_id
from moneta.ledger.outcome import Outcome
from moneta.models import ReclassifyItem, ReclassifyRun, Txn
from moneta.rules.actor import Actor
from moneta.rules.document import ruleset_version
from moneta.runs.bodies import ApplyBody
from moneta.runs.parts import amount_of, fingerprint, parts_of, snapshot, text_of
from moneta.runs.preview import view_of


def queue_apply(
    db: DbSession,
    actor: Actor,
    run_id: UUID,
    body: ApplyBody,
    match: str,
) -> Outcome:
    """Queue the accepted lines when the preview is still current.

    Returns:
        The job, or a refusal. A matching retry returns the queued job.
    """
    run = db.get(ReclassifyRun, run_id)
    if run is None:
        return Outcome(404, "not_found", {})
    early = _early(db, run, match)
    if early is not None:
        return early
    return _enqueue(db, actor, run, body)


def _early(db: DbSession, run: ReclassifyRun, match: str) -> Outcome | None:
    """Refuse a preview that is finished or out of date.

    Returns:
        A refusal, or None when the preview can still be applied.
    """
    if run.status in {"stale", "reverted"}:
        return Outcome(409, "preview_stale", {})
    refusal = _current(db, run, match)
    if refusal == "precondition_required":
        return Outcome(428, refusal, {})
    if refusal is not None:
        return Outcome(409, refusal, {})
    if run.status == "applied":
        return Outcome(200, None, {"status": "applied", "written": 0})
    return None


def _enqueue(db: DbSession, actor: Actor, run: ReclassifyRun, body: ApplyBody) -> Outcome:
    """Queue the accepted lines.

    Returns:
        The job, or a count of zero when nothing was accepted.
    """
    chosen = _chosen(db, run.id, body)
    refusal = _attestation(db, run.id, chosen, body)
    if refusal is not None:
        return Outcome(409, refusal, {})
    if not chosen:
        return Outcome(200, None, {"status": run.status, "written": 0})
    payload = _payload(run.id, actor.user_id, chosen)
    job = enqueue(db, "apply_reclassify_run", payload, actor.now)
    run.status = "applying"
    body_out = view_of(run)
    body_out["job_id"] = str(job.id)
    body_out["written"] = len(chosen)
    return Outcome(202, None, body_out)


def _current(db: DbSession, run: ReclassifyRun, match: str) -> str | None:
    """Return a refusal when the preview the person saw is no longer current.

    Returns:
        A problem code, or None. A drifted preview is marked stale.
    """
    if not match:
        return "precondition_required"
    version = run.ruleset_version != ruleset_version(db)
    if version or match != run.result_hash.hex():
        run.status = "stale"
        return "preview_stale"
    if run.status == "previewed" and _live(db, run.id) != run.result_hash:
        run.status = "stale"
        return "preview_stale"
    return None


def _live(db: DbSession, run_id: UUID) -> bytes:
    """Hash the current parts of the previewed lines.

    Returns:
        The digest.
    """
    stmt = select(ReclassifyItem).where(ReclassifyItem.run_id == run_id)
    rows = [(str(item.txn_id), snapshot(db, item.txn_id)) for item in db.scalars(stmt)]
    return fingerprint(rows)


def _chosen(db: DbSession, run_id: UUID, body: ApplyBody) -> list[UUID]:
    """Pick the lines the person accepted.

    Returns:
        Transaction ids. A scope change counts only when it is listed.
    """
    accepted = set(body.accepted_scope_change_ids or [])
    stmt = select(ReclassifyItem).where(ReclassifyItem.run_id == run_id)
    found: list[UUID] = []
    for item in db.scalars(stmt):
        if _wanted(item, body.accept_label_changes, accepted):
            found.append(item.txn_id)
    return found


def _wanted(item: ReclassifyItem, labels: bool, accepted: set[UUID]) -> bool:
    """Return whether this item is part of the acceptance."""
    if item.after.get("scope_change") is True:
        return item.txn_id in accepted
    return labels


def _attestation(
    db: DbSession,
    run_id: UUID,
    chosen: list[UUID],
    body: ApplyBody,
) -> str | None:
    """Check the per-scope summary when a chosen line changes scope.

    Returns:
        `attestation_mismatch`, or None.
    """
    if not _moves(db, run_id, chosen):
        return None
    lines, totals = _lines(db, run_id, set(chosen))
    return accept(body.attestation, lines, totals)


def _moves(db: DbSession, run_id: UUID, chosen: list[UUID]) -> bool:
    """Return whether any chosen line changes scope."""
    wanted = set(chosen)
    stmt = select(ReclassifyItem).where(ReclassifyItem.run_id == run_id)
    for item in db.scalars(stmt):
        if item.txn_id in wanted and item.after.get("scope_change") is True:
            return True
    return False


def _lines(
    db: DbSession,
    run_id: UUID,
    chosen: set[UUID],
) -> tuple[list[list[tuple[UUID, int]]], list[int]]:
    """Build the scope totals of the lines that will be written.

    Returns:
        One part list and one total per chosen line.
    """
    lines: list[list[tuple[UUID, int]]] = []
    totals: list[int] = []
    stmt = select(ReclassifyItem).where(ReclassifyItem.run_id == run_id)
    for item in db.scalars(stmt):
        if item.txn_id not in chosen:
            continue
        txn = db.get(Txn, item.txn_id)
        if txn is None:
            continue
        lines.append(_pairs(db, parts_of(item.after)))
        totals.append(txn.amount_minor)
    return lines, totals


def _pairs(db: DbSession, parts: list[dict[str, object]]) -> list[tuple[UUID, int]]:
    """Resolve the scopes of one proposed line.

    Returns:
        The scope and the amount of each part that still exists.
    """
    found: list[tuple[UUID, int]] = []
    for part in parts:
        scope = scope_id(db, text_of(part, "scope_code"))
        if scope is not None:
            found.append((scope, amount_of(part)))
    return found


def _payload(run_id: UUID, user_id: UUID, chosen: list[UUID]) -> dict[str, object]:
    """Build the job payload. Ids only.

    Returns:
        The payload.
    """
    payload: dict[str, object] = {}
    payload["run_id"] = str(run_id)
    payload["user_id"] = str(user_id)
    payload["txn_ids"] = ",".join(sorted(str(item) for item in chosen))
    return payload
