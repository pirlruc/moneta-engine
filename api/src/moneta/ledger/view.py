"""JSON for a registered line. The fingerprint and the audit diff stay out."""

from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session as DbSession

from moneta.models import Allocation, AllocationTag, AuditLog, Txn, TxnLink


def item_view(txn: Txn) -> dict[str, object]:
    """A list row.

    Returns:
        The JSON object.
    """
    return {
        "id": str(txn.id),
        "account_id": str(txn.account_id),
        "value_date": txn.value_date.isoformat(),
        "merchant_key": txn.merchant_key,
        "txn_type": txn.txn_type,
        "amount_minor": txn.amount_minor,
        "currency": txn.currency,
        "notes": txn.notes,
        "confirmed_at": txn.confirmed_at.isoformat(),
    }


def detail(db: DbSession, txn_id: UUID) -> dict[str, object] | None:
    """One registered line, its parts, its links, and its audit.

    Returns:
        The document, or None when the line is missing.
    """
    txn = db.get(Txn, txn_id)
    if txn is None:
        return None
    return _document(db, txn)


def link_view(link: TxnLink) -> dict[str, object]:
    """One link.

    Returns:
        The JSON object.
    """
    return {
        "id": str(link.id),
        "from_txn_id": str(link.from_txn_id),
        "to_txn_id": str(link.to_txn_id),
        "link_type": link.link_type,
        "created_by": link.created_by,
    }


def _document(db: DbSession, txn: Txn) -> dict[str, object]:
    """The detail document.

    Returns:
        The JSON object.
    """
    head = item_view(txn)
    head["booking_date"] = txn.booking_date.isoformat()
    head["description"] = txn.description_raw
    head["confirmed_by"] = str(txn.confirmed_by)
    head["updated_at"] = txn.updated_at.isoformat()
    head["allocations"] = _allocations(db, txn.id)
    head["links"] = _links(db, txn.id)
    head["audit"] = _events(db, txn.id)
    return head


def _allocations(db: DbSession, txn_id: UUID) -> list[dict[str, object]]:
    """The parts of one line, in position order.

    Returns:
        The JSON list.
    """
    stmt = select(Allocation).where(Allocation.txn_id == txn_id).order_by(Allocation.position)
    rows = list(db.scalars(stmt))
    tags = _tags(db, [row.id for row in rows])
    return [_part(row, tags.get(row.id, ())) for row in rows]


def _part(row: Allocation, tags: tuple[str, ...]) -> dict[str, object]:
    """One part.

    Returns:
        The JSON object.
    """
    sub = None if row.subcategory_id is None else str(row.subcategory_id)
    return {
        "id": str(row.id),
        "position": row.position,
        "amount_minor": row.amount_minor,
        "scope_id": str(row.scope_id),
        "category_id": str(row.category_id),
        "subcategory_id": sub,
        "note": row.note,
        "source": row.source,
        "tags": list(tags),
    }


def _tags(db: DbSession, ids: list[UUID]) -> dict[UUID, tuple[str, ...]]:
    """Tag ids grouped by part.

    Returns:
        The map.
    """
    if not ids:
        return {}
    stmt = select(AllocationTag.allocation_id, AllocationTag.tag_id).where(
        AllocationTag.allocation_id.in_(ids)
    )
    grouped: dict[UUID, list[str]] = {}
    for allocation_id, tag_id in db.execute(stmt):
        grouped.setdefault(allocation_id, []).append(str(tag_id))
    return {key: tuple(value) for key, value in grouped.items()}


def _links(db: DbSession, txn_id: UUID) -> list[dict[str, object]]:
    """Links on either side of the line.

    Returns:
        The JSON list.
    """
    stmt = select(TxnLink).where(or_(TxnLink.from_txn_id == txn_id, TxnLink.to_txn_id == txn_id))
    return [link_view(row) for row in db.scalars(stmt)]


def _events(db: DbSession, txn_id: UUID) -> list[dict[str, object]]:
    """Audit rows. The diff is omitted so a note is not copied out.

    Returns:
        The JSON list.
    """
    stmt = (
        select(AuditLog)
        .where(AuditLog.entity == "txn", AuditLog.entity_id == txn_id)
        .order_by(AuditLog.id)
    )
    return [_event(row) for row in db.scalars(stmt)]


def _event(row: AuditLog) -> dict[str, object]:
    """One audit row.

    Returns:
        The JSON object.
    """
    user = None if row.user_id is None else str(row.user_id)
    return {"id": row.id, "at": row.at.isoformat(), "user_id": user, "action": row.action}
