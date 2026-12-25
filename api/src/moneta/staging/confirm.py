"""Register inbox rows. Nothing here runs without a confirming session."""

from datetime import datetime
from uuid import UUID

from sqlalchemy.orm import Session as DbSession

from moneta.jobs.schedule import after_confirm
from moneta.locks import lock_rows
from moneta.migration.apply import claim
from moneta.models import (
    ImportRow,
)
from moneta.pipeline.document import proposal_digest
from moneta.staging.bodies import BulkConfirm, ConfirmBody, ConfirmItem
from moneta.staging.groups import leaves_a_member, members_of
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

    The body names every other member with the hash the person was shown.

    Returns:
        The new transaction ids, or a refusal.
    """
    row = lock_rows(db, [row_id]).get(row_id)
    if row is None:
        return _plain(404, "not_found")
    if row.status != "pending":
        return _plain(409, "conflict")
    if not _seen(row, body.proposal_hash, body.allocations):
        return _changed(row)
    members = members_of(db, row)
    refused = _named(row, members, body.members or [])
    if refused is not None:
        return refused
    return _register(db, members, _Actor(user_id, now))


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
    close_batches(db, batch_ids, actor.now)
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
    _claim_overlap(db, row, line, words, txn.id)
    mirrored = _mirror(db, txn, words, line, actor)
    if isinstance(mirrored, Verdict):
        return mirrored
    _audit(db, txn.id, actor.user_id, row)
    row.status = "confirmed"
    row.txn_id = txn.id
    row.decided_by = actor.user_id
    row.decided_at = actor.now
    return txn.id


def _claim_overlap(
    db: DbSession, row: ImportRow, line: _Amounts, words: _Text, txn_id: UUID
) -> None:
    """Claim staged overlap rows once their line is registered."""
    proposal = row.proposal
    if proposal is None or proposal.get("source") != "legacy":
        return
    claim(db, line.value, words.norm, line.amount, txn_id)


def _selected(db: DbSession, body: BulkConfirm) -> list[ImportRow] | Verdict:
    """Load the selection and require each confirmation group to be complete.

    Returns:
        The rows, or a refusal.
    """
    if len({item.row_id for item in body.items}) != len(body.items):
        return _plain(422, "invalid_body")
    locked = lock_rows(db, [item.row_id for item in body.items])
    found: list[ImportRow] = []
    for item in body.items:
        row = _shown(locked.get(item.row_id), item)
        if isinstance(row, Verdict):
            return row
        found.append(row)
    return _complete(db, found)


def _shown(row: ImportRow | None, item: ConfirmItem) -> ImportRow | Verdict:
    """Check that a selected row still awaits the decision on what the person saw.

    Returns:
        The row, or a refusal.
    """
    if row is None or row.status != "pending":
        return _plain(409, "conflict")
    if row.proposal_hash is None or item.proposal_hash != row.proposal_hash.hex():
        return _changed(row)
    return row


def _complete(db: DbSession, rows: list[ImportRow]) -> list[ImportRow] | Verdict:
    """Require every pending member of a selected group to be selected too.

    Returns:
        The same rows, or `group_incomplete`.
    """
    if leaves_a_member(db, rows):
        return _plain(422, "group_incomplete")
    return rows


def _named(row: ImportRow, members: list[ImportRow], named: list[ConfirmItem]) -> Verdict | None:
    """Check the group members the person says they saw. The clicked row may be left out.

    Returns:
        A refusal when a member is missing, unknown, named twice, or changed.
    """
    pending = {member.id: member for member in members}
    refused = _listing(row.id, set(pending), [item.row_id for item in named])
    if refused is not None:
        return refused
    checked = (_shown(pending[item.row_id], item) for item in named)
    return next((found for found in checked if isinstance(found, Verdict)), None)


def _listing(clicked: UUID, pending: set[UUID], named: list[UUID]) -> Verdict | None:
    """Compare the rows that were named with the rows that are pending in the group.

    Returns:
        A refusal when a row is named twice, is not a member, or is left out.
    """
    listed = set(named)
    if len(listed) != len(named):
        return _plain(422, "invalid_body")
    if not listed <= pending:
        return _plain(409, "conflict")
    if pending - listed - {clicked}:
        return _plain(422, "group_incomplete")
    return None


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
    body: dict[str, object] = {"proposal": row.proposal, "row_id": str(row.id)}
    return Verdict(409, "proposal_changed", body)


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
