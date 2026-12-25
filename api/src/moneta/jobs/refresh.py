"""Recompute inbox proposals after a rule changes. A job does not register a line."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.diagnostics import queue_lint
from moneta.jobs.queue import enqueue
from moneta.locks import lock_batches
from moneta.migration.carry import carried_parts
from moneta.models import Account, ImportBatch, ImportRow
from moneta.rules.document import ruleset_version
from moneta.rules.facts import staged_of
from moneta.rules.sources import compile_active
from moneta.staging.provenance import explanation_of
from moneta.staging.stage import proposal_digest, scope_code
from moneta_classify.link_model import FxTrace, LineKey, LinkLine
from moneta_classify.pipeline import classify_batch
from moneta_classify.pipeline_types import (
    LinkContext,
    PipelineInput,
    PipelineLine,
    PipelineProposal,
)
from moneta_contracts.api import AllocationDraft
from moneta_contracts.enums import TxnType
from moneta_contracts.money import confidence_band

_THRESHOLD = Decimal("0.850")
_KIND = "reclassify_staging"


def queue_open_batches(db: DbSession, when: datetime) -> None:
    """Queue one refresh for every open batch. The same payload stays one job.

    A queued job does not register a line.
    """
    version = ruleset_version(db)
    stmt = select(ImportBatch.id).where(ImportBatch.status == "open")
    for batch_id in db.scalars(stmt):
        payload: dict[str, object] = {"batch_id": str(batch_id), "ruleset_version": version}
        enqueue(db, _KIND, payload, when)
    queue_lint(db, when)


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
    return _apply(db, account, _refreshable(db, batch_id))


def _refreshable(db: DbSession, batch_id: UUID) -> list[ImportRow]:
    """Read the pending rows of a batch that no person has edited.

    Returns:
        The rows as committed now.
    """
    stmt = select(ImportRow).where(
        ImportRow.batch_id == batch_id,
        ImportRow.status == "pending",
        ImportRow.edited.is_(False),
    )
    return list(db.scalars(stmt.execution_options(populate_existing=True)))


def _unchanged(
    db: DbSession, batch_id: UUID, seen: dict[UUID, bytes | None]
) -> dict[UUID, ImportRow]:
    """Lock the batch and keep the rows that still hold the proposal that was recomputed.

    Returns:
        The rows that may be written, by id. A batch that is no longer open has none.
    """
    batch = lock_batches(db, [batch_id]).get(batch_id)
    if batch is None or batch.status != "open":
        return {}
    return {
        row.id: row
        for row in _refreshable(db, batch_id)
        if row.id in seen and row.proposal_hash == seen[row.id]
    }


def _apply(db: DbSession, account: Account, rows: list[ImportRow]) -> int:
    """Score the rows with the active rules and store the new proposal.

    Returns:
        How many rows changed. Edited rows are not in `rows`.
    """
    built = _lines(db, account, rows)
    if not built:
        return 0
    seen = {row.id: row.proposal_hash for row, _ in built}
    ids = [row.id for row, _ in built]
    batch_id = built[0][0].batch_id
    version = ruleset_version(db)
    found = _score(db, tuple(line for _, line in built))
    current = _unchanged(db, batch_id, seen)
    written = 0
    for row_id, (_, line) in zip(ids, built, strict=True):
        proposal = found.get(str(row_id))
        stored = current.get(row_id)
        if proposal is not None and stored is not None:
            _store(db, stored, proposal, version, line)
            written += 1
    return written


def _lines(
    db: DbSession, account: Account, rows: list[ImportRow]
) -> list[tuple[ImportRow, PipelineLine]]:
    """Pair each row that has a complete document with its pipeline line.

    Returns:
        The pairs, in the order of the rows.
    """
    if not rows:
        return []
    scope = scope_code(db, account)
    pairs = ((row, _line(row, account, scope)) for row in rows)
    return [(row, line) for row, line in pairs if line is not None]


def _score(db: DbSession, lines: tuple[PipelineLine, ...]) -> dict[str, PipelineProposal]:
    """Run the pipeline. Linkers and history are empty; rules are live.

    Returns:
        Proposals keyed by row id.
    """
    data = PipelineInput(
        lines,
        compile_active(db),
        (),
        None,
        {},
        LinkContext((), frozenset({"CARD TESTE"}), {}),
        _THRESHOLD,
    )
    return {item.line_id: item for item in classify_batch(data, explain=True)}


def _store(
    db: DbSession,
    row: ImportRow,
    proposal: PipelineProposal,
    version: int,
    line: PipelineLine,
) -> None:
    """Replace the proposal and its hash. The row stays pending."""
    allocations = [_part(part) for part in proposal.parts]
    source = proposal.source
    confidence = min(proposal.scope_confidence, proposal.label_confidence)
    band = confidence_band(proposal.scope_confidence, proposal.label_confidence, _THRESHOLD)
    default_scope = proposal.source == "fallback"
    carried = carried_parts(
        db,
        line.link.value_date,
        line.link.description_norm,
        line.link.amount_minor,
    )
    if carried is not None:
        allocations = carried
        source = "legacy"
        confidence = Decimal(1)
        band = confidence_band(confidence, confidence, _THRESHOLD)
        default_scope = False
    row.proposal = {
        "allocations": allocations,
        "source": source,
        "hash": proposal_digest(allocations).hex(),
        "confidence": str(confidence),
        "band": band.value,
        "default_scope": default_scope,
        "possible_duplicate_of": None,
    }
    row.explanation = explanation_of(proposal, source)
    row.proposal_hash = proposal_digest(allocations)
    row.proposal_ruleset_version = version
    row.confidence = confidence
    row.confidence_band = band.value


def _part(part: AllocationDraft) -> dict[str, object]:
    """Copy one draft without a model dump.

    Returns:
        The allocation object stored on the proposal.
    """
    item: dict[str, object] = {}
    item["amount_minor"] = part.amount_minor
    item["note"] = part.note
    item["source"] = part.source.value
    item["tags"] = list(part.tags)
    item["scope_code"] = part.scope_code
    item["category_code"] = part.category_code
    item["subcategory_code"] = part.subcategory_code
    if part.beneficiary_id is None:
        item["beneficiary_id"] = None
    else:
        item["beneficiary_id"] = str(part.beneficiary_id)
    return item


def _line(row: ImportRow, account: Account, scope: str) -> PipelineLine | None:
    """Build a pipeline line from a staged document.

    Returns:
        The line, or None when the document is incomplete.
    """
    staged = staged_of(row.parsed)
    if staged is None:
        return None
    try:
        kind = TxnType(staged.txn_type)
    except ValueError:
        return None
    link = LinkLine(
        str(row.id),
        LineKey(str(account.id), staged.merchant),
        staged.booked,
        staged.description,
        kind,
        staged.amount,
        FxTrace(None),
    )
    return PipelineLine(link, "debit" if staged.amount < 0 else "credit", account.kind, scope)
