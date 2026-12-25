"""Store an upload in the inbox. The ledger is not written."""

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session as DbSession

from moneta.locks import lock_account, lock_batches
from moneta.migration.carry import carried_parts, legacy_document
from moneta.models import Account, Allocation, ImportBatch, ImportRow, Scope, Txn, TxnLink
from moneta.rules.document import ruleset_version
from moneta.rules.sources import compile_active
from moneta.staging.decide import RowFate, fates
from moneta.staging.provenance import explanation_of
from moneta_classify.link_model import FxTrace, LineKey, LinkLine
from moneta_classify.pipeline import classify_batch
from moneta_classify.pipeline_types import (
    LinkContext,
    PipelineInput,
    PipelineLine,
    PipelineProposal,
)
from moneta_classify.rule_eval import CompiledRuleset
from moneta_contracts.enums import TxnType
from moneta_contracts.money import confidence_band
from moneta_contracts.statements import ParsedLine, ParsedStatement
from moneta_ingest.fingerprint import NormalizedLine, normalize_lines

_THRESHOLD = Decimal("0.850")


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


def stage_file(
    db: DbSession,
    account: Account,
    user_id: UUID,
    upload: Upload,
    now: datetime,
) -> StagedBatch:
    """Insert the batch and its rows. No transaction row is created.

    Returns:
        The batch counts.
    """
    lines = upload.statement.lines
    norms = normalize_lines(str(account.id), lines)
    proposed = _proposals(
        str(account.id), scope_code(db, account), lines, norms, compile_active(db)
    )
    version = ruleset_version(db)
    chosen = fates(db, account.id, lines, norms)
    batch = _batch(account, user_id, upload, chosen, now)
    db.add(batch)
    db.flush()
    for index, fate in enumerate(chosen):
        document = _carried(db, _document(proposed[index]), lines[index], norms[index])
        row = _row(batch.id, lines[index], norms[index], document, fate)
        row.proposal_ruleset_version = version
        row.explanation = explanation_of(proposed[index], document["source"])
        db.add(row)
    db.flush()
    return StagedBatch(
        batch.id,
        _count(chosen, "pending"),
        _count(chosen, "skipped"),
        _warnings(chosen),
    )


def revert_batch(db: DbSession, batch_id: UUID, *, force: bool, now: datetime) -> str | None:
    """Discard the inbox rows and this batch's registered lines.

    Returns:
        `edited` when a registered line changed after confirmation, else None.
    """
    found = db.get(ImportBatch, batch_id)
    if found is None:
        return "missing"
    lock_account(db, found.account_id)
    batch = lock_batches(db, [batch_id])[batch_id]
    if batch.status == "reverted":
        return None
    if not force and _edited(db, batch_id):
        return "edited"
    txn_ids = list(db.scalars(select(Txn.id).where(Txn.batch_id == batch_id)))
    db.execute(delete(ImportRow).where(ImportRow.batch_id == batch_id))
    if txn_ids:
        db.execute(delete(TxnLink).where(TxnLink.from_txn_id.in_(txn_ids)))
        db.execute(delete(TxnLink).where(TxnLink.to_txn_id.in_(txn_ids)))
        db.execute(delete(Allocation).where(Allocation.txn_id.in_(txn_ids)))
        db.execute(delete(Txn).where(Txn.id.in_(txn_ids)))
    batch.status = "reverted"
    batch.reverted_at = now
    return None


def existing_batch(db: DbSession, account_id: UUID, digest: bytes) -> UUID | None:
    """Return the batch that already stored this file.

    Returns:
        That batch, or None.
    """
    stmt = select(ImportBatch.id).where(
        ImportBatch.account_id == account_id,
        ImportBatch.file_sha256 == digest,
    )
    return db.scalars(stmt).first()


def scope_code(db: DbSession, account: Account) -> str:
    """Return the account's default scope code.

    Returns:
        The code, or an empty string when the account has no default.
    """
    if account.default_scope_id is None:
        return ""
    scope = db.get(Scope, account.default_scope_id)
    if scope is None:
        return ""
    return scope.code


def _proposals(
    account_id: str,
    scope: str,
    lines: list[ParsedLine],
    norms: list[NormalizedLine],
    rules: CompiledRuleset,
) -> list[PipelineProposal]:
    """Propose a label for every line. Nothing is registered.

    Returns:
        The proposals with their explanations, in file order.
    """
    built = tuple(
        _pipe(index, line, norm, account_id, scope)
        for index, (line, norm) in enumerate(zip(lines, norms, strict=True))
    )
    data = PipelineInput(
        built,
        rules,
        (),
        None,
        {},
        LinkContext((), frozenset({"CARD TESTE"}), {}),
        _THRESHOLD,
    )
    found = {item.line_id: item for item in classify_batch(data, explain=True)}
    return [found[str(index)] for index in range(len(lines))]


def _pipe(
    index: int,
    line: ParsedLine,
    norm: NormalizedLine,
    account_id: str,
    scope: str,
) -> PipelineLine:
    """Build one pipeline line.

    Returns:
        The line. Its id is the file position.
    """
    sign = "debit" if line.amount_minor < 0 else "credit"
    link = LinkLine(
        str(index),
        LineKey(account_id, norm.merchant_key),
        line.value_date,
        norm.description_norm,
        TxnType(norm.txn_type),
        line.amount_minor,
        FxTrace(line.original_currency),
    )
    return PipelineLine(link, sign, "checking", scope)


def _carried(
    db: DbSession,
    document: dict[str, object],
    line: ParsedLine,
    norm: NormalizedLine,
) -> dict[str, object]:
    """Use staged overlap rows when they sum to this line.

    Returns:
        The legacy proposal, or the classifier proposal when nothing matches.
    """
    parts = carried_parts(db, line.value_date, norm.description_norm, line.amount_minor)
    if parts is None:
        return document
    return legacy_document(document, parts, proposal_digest)


def _document(proposal: PipelineProposal) -> dict[str, object]:
    """Copy the allocations that a person would be asked to confirm.

    Returns:
        The proposal document. The hash covers the allocations only.
    """
    allocations = [part.model_dump(mode="json") for part in proposal.parts]
    confidence = min(proposal.scope_confidence, proposal.label_confidence)
    band = confidence_band(proposal.scope_confidence, proposal.label_confidence, _THRESHOLD)
    return {
        "allocations": allocations,
        "source": proposal.source,
        "hash": hashlib.sha256(_canonical(allocations)).hexdigest(),
        "confidence": str(confidence),
        "band": band.value,
        "default_scope": proposal.source == "fallback",
        "possible_duplicate_of": None,
    }


def _parts(proposal: dict[str, object]) -> list[dict[str, object]]:
    """Return the allocation objects stored on a proposal.

    Returns:
        The allocations, dropping anything that is not an object.
    """
    raw = proposal.get("allocations")
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def proposal_digest(allocations: list[dict[str, object]]) -> bytes:
    """Hash the allocations a person is asked to confirm.

    Returns:
        The SHA-256 digest stored on the inbox row.
    """
    return hashlib.sha256(_canonical(allocations)).digest()


def _canonical(allocations: list[dict[str, object]]) -> bytes:
    """Encode allocations in a stable order.

    Returns:
        The UTF-8 bytes that the proposal hash covers.
    """
    return json.dumps(allocations, sort_keys=True, separators=(",", ":")).encode()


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


def _row(
    batch_id: UUID,
    line: ParsedLine,
    norm: NormalizedLine,
    proposal: dict[str, object],
    fate: RowFate,
) -> ImportRow:
    """Build one inbox row.

    Returns:
        The row.
    """
    marked = dict(proposal)
    if fate.possible_duplicate_of is not None:
        marked["possible_duplicate_of"] = str(fate.possible_duplicate_of)
    return ImportRow(
        batch_id=batch_id,
        row_no=line.row_no,
        parsed=_parsed(line, norm),
        value_date=line.value_date,
        fingerprint=norm.fingerprint,
        occurrence=norm.occurrence,
        duplicate_of_txn_id=fate.duplicate_of_txn_id,
        duplicate_of_row_id=fate.duplicate_of_row_id,
        proposal=marked,
        proposal_hash=proposal_digest(_parts(proposal)),
        confidence=Decimal(str(proposal["confidence"])),
        confidence_band=str(proposal["band"]),
        status=fate.status,
        skip_reason=fate.skip_reason,
    )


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


def _edited(db: DbSession, batch_id: UUID) -> bool:
    """Return whether a registered line of this batch changed after confirmation.

    Returns:
        True when revert must refuse.
    """
    stmt = (
        select(func.count())
        .select_from(Txn)
        .where(
            Txn.batch_id == batch_id,
            Txn.updated_at > Txn.confirmed_at,
            # Lines registered by 0.1.0 took `updated_at` from the database clock.
            Txn.updated_at != Txn.created_at,
        )
    )
    return int(db.scalar(stmt) or 0) > 0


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
