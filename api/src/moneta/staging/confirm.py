"""Register inbox rows. Nothing here runs without a confirming session."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.schedule import after_confirm
from moneta.migration.apply import claim
from moneta.models import (
    ImportRow,
)
from moneta.staging.bodies import BulkConfirm, ConfirmBody
from moneta.staging.ledger import (
    Verdict,
    _Actor,
    _amount,
    _Amounts,
    _amounts,
    _audit,
    _mirror,
    _parts,
    _plain,
    _scope_id,
    _Text,
    _text,
    _txn,
    close_batches,
)
from moneta.staging.stage import proposal_digest
from moneta_contracts.api import (
    AllocationDraft,
    Attestation,
    ScopeAttestation,
    attestations_match,
    check_allocations,
)
from moneta_contracts.errors import ContractInvalid

_HASH = 64


def confirm_one(
    db: DbSession, row_id: UUID, body: ConfirmBody, user_id: UUID, now: datetime
) -> Verdict:
    """Register one row, and the other pending rows in its confirmation group.

    Returns:
        The new transaction ids, or a refusal.
    """
    row = db.get(ImportRow, row_id)
    if row is None:
        return _plain(404, "not_found")
    if row.status != "pending":
        return _plain(409, "conflict")
    if not _seen(row, body.proposal_hash, body.allocations):
        return _changed(row)
    return _register(db, _members(db, row), _Actor(user_id, now))


def confirm_many(db: DbSession, body: BulkConfirm, user_id: UUID, now: datetime) -> Verdict:
    """Register every selected row when the attestation matches.

    Returns:
        The new transaction ids, or a refusal.
    """
    rows = _selected(db, body)
    if isinstance(rows, Verdict):
        return rows
    expected = _expected(db, rows)
    if isinstance(expected, Verdict):
        return expected
    if not attestations_match(expected, body.attestation):
        return _plain(409, "attestation_mismatch")
    return _register(db, rows, _Actor(user_id, now))


def _register(db: DbSession, rows: list[ImportRow], actor: _Actor) -> Verdict:
    """Write the ledger rows for a checked set.

    Returns:
        The transaction ids, or the first refusal.
    """
    written: list[str] = []
    for row in rows:
        txn_id = _one(db, row, actor)
        if isinstance(txn_id, Verdict):
            return txn_id
        written.append(str(txn_id))
    batch_ids = {row.batch_id for row in rows}
    close_batches(db, batch_ids)
    after_confirm(db, actor.now, len(written), batch_ids)
    return Verdict(200, None, {"status": "confirmed", "txn_ids": written})


def _one(db: DbSession, row: ImportRow, actor: _Actor) -> UUID | Verdict:
    """Register one staged line from its stored proposal.

    Returns:
        The transaction id, or a refusal.
    """
    drafts = _drafts(row)
    if isinstance(drafts, Verdict):
        return drafts
    line = _amounts(row)
    words = _text(row)
    if line is None or words is None:
        return _plain(422, "invalid_body")
    txn = _txn(db, row, words, line, actor)
    db.add(txn)
    db.flush()
    refused = _parts(db, txn, drafts, row)
    if refused is not None:
        return refused
    _claim_overlap(db, row, line, words)
    mirrored = _mirror(db, txn, words, line, actor)
    if isinstance(mirrored, Verdict):
        return mirrored
    _audit(db, txn.id, actor.user_id, row)
    row.status = "confirmed"
    row.txn_id = txn.id
    row.decided_by = actor.user_id
    row.decided_at = actor.now
    return txn.id


def _claim_overlap(db: DbSession, row: ImportRow, line: _Amounts, words: _Text) -> None:
    """Remove staged overlap rows once their line is registered."""
    proposal = row.proposal
    if proposal is None or proposal.get("source") != "legacy":
        return
    claim(db, line.value, words.norm, line.amount)


def _selected(db: DbSession, body: BulkConfirm) -> list[ImportRow] | Verdict:
    """Load the selection and require each confirmation group to be complete.

    Returns:
        The rows, or a refusal.
    """
    if len({item.row_id for item in body.items}) != len(body.items):
        return _plain(422, "invalid_body")
    found: list[ImportRow] = []
    for item in body.items:
        row = db.get(ImportRow, item.row_id)
        if row is None or row.status != "pending":
            return _plain(409, "conflict")
        if row.proposal_hash is None or item.proposal_hash != row.proposal_hash.hex():
            return _changed(row)
        found.append(row)
    return _complete(db, found)


def _complete(db: DbSession, rows: list[ImportRow]) -> list[ImportRow] | Verdict:
    """Require every pending member of a selected group to be selected too.

    Returns:
        The same rows, or `group_incomplete`.
    """
    chosen = {row.id for row in rows}
    for row in rows:
        members = _members(db, row)
        if any(member.id not in chosen for member in members):
            return _plain(422, "group_incomplete")
    return rows


def _seen(row: ImportRow, digest: str, parts: list[AllocationDraft]) -> bool:
    """Return whether the client still holds the stored proposal."""
    dumped = [part.model_dump(mode="json") for part in parts]
    stored = b"" if row.proposal_hash is None else row.proposal_hash
    presented = bytes.fromhex(digest) if len(digest) == _HASH else b""
    return presented == stored and proposal_digest(dumped) == stored


def _changed(row: ImportRow) -> Verdict:
    """Return the proposal the person has not yet seen.

    Returns:
        A 409 verdict.
    """
    return Verdict(409, "proposal_changed", {"proposal": row.proposal})


def _members(db: DbSession, row: ImportRow) -> list[ImportRow]:
    """Return the pending rows confirmed together with this one.

    Returns:
        The row alone when it has no confirmation group.
    """
    if row.group_id is None:
        return [row]
    stmt = select(ImportRow).where(
        ImportRow.group_id == row.group_id,
        ImportRow.status == "pending",
    )
    return list(db.scalars(stmt.order_by(ImportRow.row_no)))


def _drafts(row: ImportRow) -> list[AllocationDraft] | Verdict:
    """Read and check the stored allocations.

    Returns:
        The drafts, or a refusal.
    """
    raw = {} if row.proposal is None else row.proposal
    parts = raw.get("allocations")
    if not isinstance(parts, list):
        return _plain(422, "invalid_body")
    try:
        drafts = [AllocationDraft.model_validate(part) for part in parts]
        check_allocations(_amount(row), drafts)
    except (ContractInvalid, ValueError):
        return _plain(422, "invalid_body")
    return drafts


def _expected(db: DbSession, rows: list[ImportRow]) -> Attestation | Verdict:
    """Recompute the per-scope summary from the stored proposals.

    Returns:
        The attestation, or a refusal when a scope code is unknown.
    """
    totals: dict[UUID, list[int]] = {}
    signed = 0
    for row in rows:
        drafts = _drafts(row)
        if isinstance(drafts, Verdict):
            return drafts
        signed += _amount(row)
        seen: set[UUID] = set()
        refused = _scopes(db, drafts, totals, seen)
        if refused is not None:
            return refused
    by_scope = [
        ScopeAttestation(scope_id=scope_id, count=found[0], total_minor=found[1])
        for scope_id, found in totals.items()
    ]
    return Attestation(by_scope=by_scope, total_count=len(rows), total_minor=signed)


def _scopes(
    db: DbSession,
    drafts: list[AllocationDraft],
    totals: dict[UUID, list[int]],
    seen: set[UUID],
) -> Verdict | None:
    """Add one line's parts to the scope totals.

    Returns:
        A refusal when a scope code does not exist.
    """
    for part in drafts:
        scope_id = _scope_id(db, part.scope_code)
        if scope_id is None:
            return _plain(422, "scope_required")
        bucket = totals.setdefault(scope_id, [0, 0])
        bucket[1] += part.amount_minor
        if scope_id not in seen:
            bucket[0] += 1
            seen.add(scope_id)
    return None
