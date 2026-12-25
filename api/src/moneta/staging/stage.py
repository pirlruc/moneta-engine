"""Store an upload in the inbox. The ledger is not written."""

import hashlib
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import insert, select
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.refresh import queue_batches
from moneta.migration.carry import carried_many
from moneta.models import Account, ImportBatch, ImportRow
from moneta.pipeline.aliases import stored_aliases
from moneta.pipeline.build import build_input
from moneta.pipeline.document import Asked, Drafted, draft
from moneta.pipeline.groups import group_ids
from moneta.pipeline.labels import parent_parts
from moneta.pipeline.subjects import Owner, Subject, of_line, owner_of
from moneta.staging.decide import RowFate, fates
from moneta_classify.link_model import ParentPart
from moneta_contracts.statements import ParsedLine, ParsedStatement
from moneta_ingest.fingerprint import NormalizedLine, normalize_lines

_SECONDS = 10


@dataclass(frozen=True)
class StagedBatch:
    """The inbox batch an upload created."""

    id: UUID
    pending: int
    skipped: int
    possible_duplicates: int


@dataclass(frozen=True)
class Upload:
    """The file bytes and the statement the parser returned."""

    name: str
    kind: str
    data: bytes
    statement: ParsedStatement


@dataclass(frozen=True)
class _Staged:
    """One line on its way into the inbox."""

    row_id: UUID
    line: ParsedLine
    norm: NormalizedLine
    fate: RowFate


def stage_file(
    db: DbSession,
    account: Account,
    user_id: UUID,
    upload: Upload,
    now: datetime,
) -> StagedBatch:
    """Insert the batch and its rows, and queue their refresh. No transaction row is created.

    Returns:
        The batch counts.
    """
    lines = upload.statement.lines
    norms = normalize_lines(str(account.id), lines, stored_aliases(db))
    chosen = fates(db, account.id, lines, norms)
    staged = [_Staged(uuid4(), *each) for each in zip(lines, norms, chosen, strict=True)]
    batch = _batch(account, user_id, upload, chosen, now)
    db.add(batch)
    db.flush()
    _insert(db, batch.id, owner_of(db, account), staged)
    queue_batches(db, [batch.id], now)
    return StagedBatch(
        batch.id,
        _count(chosen, "pending"),
        _count(chosen, "skipped"),
        _warnings(chosen),
    )


def _insert(db: DbSession, batch_id: UUID, owner: Owner, staged: list[_Staged]) -> None:
    """Propose a label for every line and insert the rows together."""
    subjects = [_subject(owner, item) for item in staged]
    carried = _carried(db, staged)
    built = build_input(db, subjects, _held(carried), seconds=_SECONDS)
    targets = {str(item.row_id): _target(item) for item in staged}
    drafts, fees = draft(built, Asked(subjects, targets, carried))
    pending = {str(item.row_id) for item in staged if item.fate.status == "pending"}
    groups = group_ids(fees, pending)
    values = [
        _row(batch_id, item, drafts[str(item.row_id)])
        | {
            "group_id": groups.get(str(item.row_id)),
            "proposal_ruleset_version": built.ruleset_version,
        }
        for item in staged
    ]
    if values:
        db.execute(insert(ImportRow), values, execution_options={"render_nulls": True})


def _subject(owner: Owner, item: _Staged) -> Subject:
    """Describe one line, naming the registered line it repeats.

    Returns:
        The subject.
    """
    found = of_line(owner, str(item.row_id), item.line, item.norm)
    return Subject(found.link, owner, item.fate.duplicate_of_txn_id)


def _target(item: _Staged) -> dict[str, str]:
    """Say how a link names this line. A repeated line stands for what it repeats.

    Returns:
        The reference.
    """
    if item.fate.duplicate_of_txn_id is not None:
        return {"parent_txn_id": str(item.fate.duplicate_of_txn_id)}
    return {"parent_row_id": str(item.fate.duplicate_of_row_id or item.row_id)}


def _carried(db: DbSession, staged: list[_Staged]) -> dict[str, list[dict[str, object]]]:
    """Find the lines that staged overlap rows label.

    Returns:
        The allocations, by row id.
    """
    wanted = [
        (item.line.value_date, item.norm.description_norm, item.line.amount_minor)
        for item in staged
    ]
    found = zip(staged, carried_many(db, wanted), strict=True)
    return {str(item.row_id): parts for item, parts in found if parts is not None}


def _held(carried: dict[str, list[dict[str, object]]]) -> dict[str, list[ParentPart]]:
    """Let a fee or refund of the same file follow the carried labels.

    Returns:
        The parts, by row id.
    """
    return {key: parent_parts(parts) for key, parts in carried.items()}


def existing_batch(db: DbSession, account_id: UUID, digest: bytes) -> UUID | None:
    """Return the batch that holds this file. A reverted batch does not hold it.

    Returns:
        That batch, or None.
    """
    stmt = select(ImportBatch.id).where(
        ImportBatch.account_id == account_id,
        ImportBatch.file_sha256 == digest,
        ImportBatch.status != "reverted",
    )
    return db.scalars(stmt).first()


def _batch(
    account: Account,
    user_id: UUID,
    upload: Upload,
    chosen: list[RowFate],
    now: datetime,
) -> ImportBatch:
    """Build the batch row. The file bytes are not stored.

    Returns:
        The batch.
    """
    return ImportBatch(
        account_id=account.id,
        file_sha256=hashlib.sha256(upload.data).digest(),
        file_name=upload.name,
        file_size=len(upload.data),
        detected_type=upload.kind,
        period_start=upload.statement.period_start,
        period_end=upload.statement.period_end,
        status="open",
        stats={
            "pending": _count(chosen, "pending"),
            "skipped": _count(chosen, "skipped"),
            "possible_duplicates": _warnings(chosen),
        },
        created_by=user_id,
        created_at=now,
    )


def _row(batch_id: UUID, item: _Staged, drafted: Drafted) -> dict[str, object]:
    """Describe one inbox row.

    Returns:
        The column values.
    """
    marked = dict(drafted.proposal)
    if item.fate.possible_duplicate_of is not None:
        marked["possible_duplicate_of"] = str(item.fate.possible_duplicate_of)
    return {
        "id": item.row_id,
        "batch_id": batch_id,
        "row_no": item.line.row_no,
        "parsed": _parsed(item.line, item.norm),
        "value_date": item.line.value_date,
        "fingerprint": item.norm.fingerprint,
        "occurrence": item.norm.occurrence,
        "duplicate_of_txn_id": item.fate.duplicate_of_txn_id,
        "duplicate_of_row_id": item.fate.duplicate_of_row_id,
        "proposal": marked,
        "proposal_hash": drafted.digest,
        "explanation": drafted.explanation,
        "confidence": Decimal(str(marked["confidence"])),
        "confidence_band": str(marked["band"]),
        "edited": False,
        "status": item.fate.status,
        "skip_reason": item.fate.skip_reason,
    }


def _parsed(line: ParsedLine, norm: NormalizedLine) -> dict[str, object]:
    """Copy the fields the inbox shows. The account hint is not among them.

    Returns:
        The parsed document.
    """
    return {
        "booking_date": line.booking_date.isoformat(),
        "value_date": line.value_date.isoformat(),
        "description": line.description,
        "description_norm": norm.description_norm,
        "merchant_key": norm.merchant_key,
        "txn_type": norm.txn_type,
        "amount_minor": line.amount_minor,
        "currency": line.currency,
        "balance_after_minor": line.balance_after_minor,
        "original_amount_minor": line.original_amount_minor,
        "original_currency": line.original_currency,
        "fx_rate": None if line.fx_rate is None else str(line.fx_rate),
    }


def _count(chosen: list[RowFate], status: str) -> int:
    """Count fates of one status.

    Returns:
        The count.
    """
    return sum(1 for item in chosen if item.status == status)


def _warnings(chosen: list[RowFate]) -> int:
    """Count close matches that stay pending.

    Returns:
        The count.
    """
    return sum(1 for item in chosen if item.possible_duplicate_of is not None)
