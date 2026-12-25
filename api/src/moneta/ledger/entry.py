"""Manual cash entry and links between registered lines."""

from datetime import datetime
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from moneta.ledger.bodies import LinkBody, ManualEntry
from moneta.ledger.outcome import Outcome
from moneta.ledger.parts import prepared, store
from moneta.ledger.view import detail, link_view
from moneta.locks import lock_txns
from moneta.models import Account, AuditLog, Txn, TxnLink
from moneta_contracts.statements import ParsedLine
from moneta_ingest.fingerprint import row_fingerprint
from moneta_ingest.normalize import description_norm, merchant_key


def manual_entry(db: DbSession, body: ManualEntry, user_id: UUID, now: datetime) -> Outcome:
    """Register a cash line. The form submission is the confirmation.

    Returns:
        The detail, or a refusal.
    """
    account = db.get(Account, body.account_id)
    if account is None:
        return Outcome(404, "not_found", {})
    if account.kind != "cash":
        return Outcome(422, "cash_account_required", {})
    if account.currency.strip() != body.currency:
        return Outcome(422, "invalid_body", {})
    return _insert(db, account, body, user_id, now)


def add_link(db: DbSession, txn_id: UUID, body: LinkBody, user_id: UUID, now: datetime) -> Outcome:
    """Link two registered lines. A repeated type on the same line is a conflict.

    Returns:
        The link, or a refusal.
    """
    locked = lock_txns(db, [txn_id, body.to_txn_id])
    left = locked.get(txn_id)
    right = locked.get(body.to_txn_id)
    if left is None or right is None:
        return Outcome(404, "not_found", {})
    if left.id == right.id:
        return Outcome(422, "invalid_body", {})
    link = TxnLink(
        from_txn_id=left.id,
        to_txn_id=right.id,
        link_type=body.link_type.value,
        created_by="manual",
    )
    db.add(link)
    left.updated_at = now
    right.updated_at = now
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return Outcome(409, "conflict", {})
    _record(db, left.id, user_id, "link", {"link_type": link.link_type})
    return Outcome(201, None, link_view(link))


def remove_link(
    db: DbSession, txn_id: UUID, link_id: UUID, user_id: UUID, now: datetime
) -> Outcome:
    """Delete a link that touches this line.

    Returns:
        An empty success, or a refusal.
    """
    link = db.get(TxnLink, link_id)
    if link is None or txn_id not in {link.from_txn_id, link.to_txn_id}:
        return Outcome(404, "not_found", {})
    if len(lock_txns(db, [link.from_txn_id, link.to_txn_id])) < 2:
        return Outcome(404, "not_found", {})
    _touch(db, link.from_txn_id, now)
    _touch(db, link.to_txn_id, now)
    _record(db, link.from_txn_id, user_id, "unlink", {"link_type": link.link_type})
    db.delete(link)
    return Outcome(204, None, {})


def _insert(
    db: DbSession, account: Account, body: ManualEntry, user_id: UUID, now: datetime
) -> Outcome:
    """Insert the cash line and its parts.

    Returns:
        The detail, or a refusal.
    """
    parts = prepared(db, body.amount_minor, list(body.allocations))
    if isinstance(parts, Outcome):
        return parts
    txn = _txn(account, body, user_id, now)
    db.add(txn)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return Outcome(409, "conflict", {})
    store(db, txn.id, parts)
    _record(db, txn.id, user_id, "create", {"fields": ["manual"]})
    document = detail(db, txn.id)
    return Outcome(201, None, {} if document is None else document)


def _txn(account: Account, body: ManualEntry, user_id: UUID, now: datetime) -> Txn:
    """Build the cash line. The caller flushes it.

    Returns:
        The unsaved transaction.
    """
    norm = description_norm(body.description)
    merchant = merchant_key(norm, body.txn_type, body.amount_minor)[0]
    line = ParsedLine(
        row_no=1,
        booking_date=body.booking_date,
        value_date=body.value_date,
        description=body.description,
        amount_minor=body.amount_minor,
        currency=body.currency,
    )
    return Txn(
        account_id=account.id,
        booking_date=body.booking_date,
        value_date=body.value_date,
        description_raw=body.description,
        description_norm=norm,
        merchant_key=merchant,
        txn_type=body.txn_type.value,
        amount_minor=body.amount_minor,
        currency=body.currency,
        fingerprint=row_fingerprint(str(account.id), line, norm),
        occurrence=0,
        confirmed_by=user_id,
        confirmed_at=now,
        updated_at=now,
        notes=body.notes,
    )


def _touch(db: DbSession, txn_id: UUID, now: datetime) -> None:
    """Mark a line edited so a later revert can see the link change."""
    txn = db.get(Txn, txn_id)
    if txn is not None:
        txn.updated_at = now


def _record(
    db: DbSession, txn_id: UUID, user_id: UUID, action: str, diff: dict[str, object]
) -> None:
    """Record a change. The diff does not include the description."""
    db.add(AuditLog(user_id=user_id, entity="txn", entity_id=txn_id, action=action, diff=diff))
