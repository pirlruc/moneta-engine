"""Recompute inbox proposals after a rule changes. A job does not register a line."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.diagnostics import queue_lint
from moneta.jobs.memory import held as model_held
from moneta.jobs.queue import enqueue
from moneta.locks import lock_batches
from moneta.migration.carry import carried_many
from moneta.models import Account, ImportBatch, ImportRow
from moneta.pipeline.build import build_input
from moneta.pipeline.document import Asked, Drafted, draft
from moneta.pipeline.groups import group_ids
from moneta.pipeline.labels import parent_parts
from moneta.pipeline.subjects import Subject, of_rows, owner_of
from moneta.rules.document import ruleset_version

_KIND = "reclassify_staging"
_SECONDS = 30


@dataclass(frozen=True)
class Requested:
    """A refresh that was asked for."""

    updated: int
    job_id: UUID | None


@dataclass(frozen=True)
class _Scored:
    """The new proposals of the pending rows of a batch."""

    seen: dict[UUID, bytes | None]
    drafts: dict[str, Drafted]
    fees: dict[str, str]
    version: int


def queue_open_batches(db: DbSession, when: datetime) -> None:
    """Queue one refresh for every open batch. The same payload stays one job.

    A queued job does not register a line.
    """
    queue_batches(db, open_batches(db), when)
    queue_lint(db, when)


def queue_batches(db: DbSession, batch_ids: Sequence[UUID], when: datetime) -> list[UUID]:
    """Queue one refresh for each batch, for the ruleset as it is now.

    Returns:
        The waiting job of each batch.
    """
    if not batch_ids:
        return []
    version = ruleset_version(db)
    payloads: list[dict[str, object]] = [
        {"batch_id": str(batch_id), "ruleset_version": version} for batch_id in batch_ids
    ]
    return [enqueue(db, _KIND, payload, when).id for payload in payloads]


def open_batches(db: DbSession) -> Sequence[UUID]:
    """Name the batches that still have rows to decide.

    Returns:
        Their ids, in the order every writer locks them.
    """
    stmt = select(ImportBatch.id).where(ImportBatch.status == "open").order_by(ImportBatch.id)
    return db.scalars(stmt).all()


def request_refresh(db: DbSession, batch_id: UUID, when: datetime) -> Requested | None:
    """Ask the worker to recompute a batch. Nothing is recomputed here.

    Returns:
        How many rows will be recomputed and the job, or None when the batch is missing. A
        batch with nothing to recompute has no job.
    """
    batch = db.get(ImportBatch, batch_id)
    if batch is None:
        return None
    account = db.get_one(Account, batch.account_id)
    rows = of_rows(owner_of(db, account), _pending(db, batch_id)) if batch.status == "open" else []
    count = sum(1 for row, _ in rows if not row.edited)
    if count == 0:
        return Requested(0, None)
    return Requested(count, queue_batches(db, [batch_id], when)[0])


def refresh_batch(db: DbSession, batch_id: UUID) -> int | None:
    """Recompute pending rows the person has not edited.

    The pipeline runs without a lock. The batch is locked afterwards, and a row that was
    decided, edited, rewritten, or removed in the meantime is left as it is.

    Returns:
        How many rows were rewritten, or None when the batch is missing.
    """
    batch = db.get(ImportBatch, batch_id)
    if batch is None:
        return None
    account = db.get(Account, batch.account_id)
    if account is None:
        return 0
    return _apply(db, account, batch_id)


def _pending(db: DbSession, batch_id: UUID) -> list[ImportRow]:
    """Read the pending rows of a batch.

    Returns:
        The rows as committed now, in file order.
    """
    stmt = (
        select(ImportRow)
        .where(ImportRow.batch_id == batch_id, ImportRow.status == "pending")
        .order_by(ImportRow.row_no)
    )
    return list(db.scalars(stmt.execution_options(populate_existing=True)))


def _apply(db: DbSession, account: Account, batch_id: UUID) -> int:
    """Score the pending rows, then lock the batch and store what still applies.

    An edited row is scored so that its fees can follow it, and it is not rewritten.

    Returns:
        How many rows changed.
    """
    built = of_rows(owner_of(db, account), _pending(db, batch_id))
    if all(row.edited for row, _ in built):
        return 0
    scored = _score(db, built)
    batch = lock_batches(db, [batch_id]).get(batch_id)
    if batch is None or batch.status != "open":
        return 0
    return _store(db, _pending(db, batch_id), scored)


def _score(db: DbSession, built: list[tuple[ImportRow, Subject]]) -> _Scored:
    """Run the pipeline over the rows with the shared input. No lock is held.

    Returns:
        The proposals and what each row held when it was read.
    """
    subjects = [subject for _, subject in built]
    carried = _carried(db, built)
    held = {str(row.id): parent_parts(_allocations(row.proposal)) for row, _ in built if row.edited}
    held |= {key: parent_parts(parts) for key, parts in carried.items()}
    ready = build_input(db, subjects, held, seconds=_SECONDS, model=model_held())
    targets = {str(row.id): {"parent_row_id": str(row.id)} for row, _ in built}
    drafts, fees = draft(ready, Asked(subjects, targets, carried))
    seen = {row.id: row.proposal_hash for row, _ in built}
    return _Scored(seen, drafts, fees, ready.ruleset_version)


def _carried(
    db: DbSession, built: list[tuple[ImportRow, Subject]]
) -> dict[str, list[dict[str, object]]]:
    """Find the unedited rows that staged overlap rows label.

    Returns:
        The allocations, by row id.
    """
    free = [subject.link for row, subject in built if not row.edited]
    wanted = [(line.value_date, line.description_norm, line.amount_minor) for line in free]
    found = zip(free, carried_many(db, wanted), strict=True)
    return {line.line_id: parts for line, parts in found if parts is not None}


def _allocations(proposal: dict[str, object] | None) -> list[dict[str, object]]:
    """Return the allocation objects stored on a proposal.

    Returns:
        The allocations, dropping anything that is not an object.
    """
    raw = (proposal or {}).get("allocations")
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def _store(db: DbSession, rows: list[ImportRow], scored: _Scored) -> int:
    """Write the rows that still hold what was scored, and their confirmation groups.

    Returns:
        How many proposals were rewritten.
    """
    current = [row for row in rows if scored.seen.get(row.id, b"") == row.proposal_hash]
    groups = group_ids(scored.fees, {str(row.id) for row in rows})
    written = 0
    for row in current:
        row.group_id = groups.get(str(row.id))
        if not row.edited:
            _write(row, scored.drafts[str(row.id)], scored.version)
            written += 1
    db.flush()
    return written


def _write(row: ImportRow, drafted: Drafted, version: int) -> None:
    """Replace the proposal and its hash. A duplicate warning stays."""
    warned = (row.proposal or {}).get("possible_duplicate_of")
    row.proposal = {**drafted.proposal, "possible_duplicate_of": warned}
    row.explanation = drafted.explanation
    row.proposal_hash = drafted.digest
    row.proposal_ruleset_version = version
    row.confidence = Decimal(str(drafted.proposal["confidence"]))
    row.confidence_band = str(drafted.proposal["band"])
