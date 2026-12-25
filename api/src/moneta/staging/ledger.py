"""Write a confirmed line. The caller has already checked the proposal hash."""

import hashlib
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from moneta.models import (
    Account,
    Allocation,
    AllocationTag,
    AuditLog,
    Category,
    ImportBatch,
    ImportRow,
    Scope,
    Subcategory,
    Tag,
    Txn,
    TxnLink,
)
from moneta.reading import day_of
from moneta.staging.decide import waiting_rows
from moneta.staging.provenance import provenance_of
from moneta_contracts.api import AllocationDraft


@dataclass(frozen=True)
class Verdict:
    """The outcome of one inbox action."""

    status: int
    code: str | None
    body: dict[str, object]


@dataclass(frozen=True)
class _Actor:
    """The person and the clock of one confirmation."""

    user_id: UUID
    now: datetime


@dataclass(frozen=True)
class _Text:
    """The words copied from a staged line onto the ledger."""

    description: str
    norm: str
    merchant: str
    txn_type: str
    currency: str


@dataclass(frozen=True)
class _Amounts:
    """The dates and amounts of a staged line."""

    booking: date
    value: date
    amount: int
    balance: int | None


def _parts(
    db: DbSession, txn: Txn, drafts: list[AllocationDraft], row: ImportRow
) -> Verdict | None:
    """Insert the allocations of one registered line.

    Returns:
        A refusal when a code does not resolve.
    """
    for position, part in enumerate(drafts):
        built = _allocation(db, txn.id, position, part, row)
        if isinstance(built, Verdict):
            return built
        db.add(built[0])
        db.flush()
        for tag_id in built[1]:
            db.add(AllocationTag(allocation_id=built[0].id, tag_id=tag_id))
    return None


def _allocation(
    db: DbSession,
    txn_id: UUID,
    position: int,
    part: AllocationDraft,
    row: ImportRow,
) -> tuple[Allocation, list[UUID]] | Verdict:
    """Resolve one part to ledger ids.

    Returns:
        The allocation and its tag ids, or a refusal.
    """
    scope_id = _scope_id(db, part.scope_code)
    category_id = _category_id(db, part.category_code)
    if scope_id is None:
        return _plain(422, "scope_required")
    if category_id is None:
        return _plain(422, "invalid_body")
    sub_id = _subcategory_id(db, category_id, part.subcategory_code)
    if part.subcategory_code is not None and sub_id is None:
        return _plain(422, "invalid_body")
    tags = _tag_ids(db, part.tags)
    if tags is None:
        return _plain(422, "invalid_body")
    why = provenance_of(row)
    created = Allocation(
        rule_id=why.rule_id,
        rule_version=why.rule_version,
        model_version=why.model_version,
        txn_id=txn_id,
        position=position,
        amount_minor=part.amount_minor,
        scope_id=scope_id,
        category_id=category_id,
        subcategory_id=sub_id,
        beneficiary_id=part.beneficiary_id,
        note=part.note,
        source=part.source.value,
        confidence=row.confidence,
    )
    return created, tags


def _mirror(db: DbSession, txn: Txn, words: _Text, line: _Amounts, actor: _Actor) -> Verdict | None:
    """Create the cash-account transfer a withdrawal confirms.

    Returns:
        A refusal when the line is a withdrawal and no cash account exists.
    """
    if words.txn_type != "withdrawal":
        return None
    cash = db.scalars(select(Account).where(Account.kind == "cash").order_by(Account.id)).first()
    if cash is None:
        return _plain(422, "cash_account_required")
    mirror = Txn(
        account_id=cash.id,
        batch_id=txn.batch_id,
        booking_date=line.booking,
        value_date=line.value,
        description_raw=words.description,
        description_norm=words.norm,
        merchant_key=words.merchant,
        txn_type="transfer_in",
        amount_minor=abs(line.amount),
        currency=words.currency,
        fingerprint=hashlib.sha256(txn.fingerprint + b"mirror").digest(),
        occurrence=txn.occurrence,
        confirmed_by=actor.user_id,
        confirmed_at=actor.now,
        created_at=actor.now,
        updated_at=actor.now,
    )
    db.add(mirror)
    db.flush()
    copied = _copy_positive(db, txn.id, mirror)
    if copied is not None:
        return copied
    link = TxnLink(
        from_txn_id=txn.id,
        to_txn_id=mirror.id,
        link_type="cash_withdrawal",
        created_by="auto",
    )
    db.add(link)
    return None


def _copy_positive(db: DbSession, source_id: UUID, mirror: Txn) -> Verdict | None:
    """Copy the withdrawal's labels onto the positive mirror.

    Returns:
        A refusal when the source has no allocation.
    """
    stmt = select(Allocation).where(Allocation.txn_id == source_id).order_by(Allocation.position)
    source = db.scalars(stmt).first()
    if source is None:
        return _plain(422, "invalid_body")
    db.add(
        Allocation(
            txn_id=mirror.id,
            position=0,
            amount_minor=mirror.amount_minor,
            scope_id=source.scope_id,
            category_id=_category_id(db, "transferencias") or source.category_id,
            source="inherited",
            confidence=source.confidence,
        )
    )
    return None


def _txn(db: DbSession, row: ImportRow, words: _Text, line: _Amounts, actor: _Actor) -> Txn:
    """Build the registered line. The caller flushes it.

    Returns:
        The unsaved transaction.
    """
    batch = db.get(ImportBatch, row.batch_id)
    account_id = row.batch_id if batch is None else batch.account_id
    return Txn(
        account_id=account_id,
        batch_id=row.batch_id,
        booking_date=line.booking,
        value_date=line.value,
        description_raw=words.description,
        description_norm=words.norm,
        merchant_key=words.merchant,
        txn_type=words.txn_type,
        amount_minor=line.amount,
        currency=words.currency,
        balance_after_minor=line.balance,
        fingerprint=row.fingerprint,
        occurrence=_occurrence(db, account_id, row),
        original_amount_minor=_integer(row.parsed.get("original_amount_minor")),
        original_currency=_string(row.parsed.get("original_currency")),
        fx_rate=_rate(row.parsed.get("fx_rate")),
        confirmed_by=actor.user_id,
        confirmed_at=actor.now,
        created_at=actor.now,
        updated_at=actor.now,
    )


def _occurrence(db: DbSession, account_id: UUID, row: ImportRow) -> int:
    """Choose the rank of a line among the equal lines of its account.

    Only a row that a person reopened can meet its own rank again. It then takes the next one
    that neither a registered line nor a waiting row holds.

    Returns:
        The occurrence to register.
    """
    if row.decided_by is None:
        return row.occurrence
    registered = select(Txn.occurrence).where(
        Txn.account_id == account_id,
        Txn.fingerprint == row.fingerprint,
    )
    waiting = waiting_rows(account_id).where(
        ImportRow.fingerprint == row.fingerprint,
        ImportRow.id != row.id,
    )
    taken = {*db.scalars(registered), *(other.occurrence for other in db.scalars(waiting))}
    return row.occurrence if row.occurrence not in taken else max(taken) + 1


def _integer(value: object) -> int | None:
    """Return the value when it is a whole number."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _string(value: object) -> str | None:
    """Return the value when it is a string."""
    return value if isinstance(value, str) else None


def _rate(value: object) -> Decimal | None:
    """Return the exchange rate stored as text."""
    return Decimal(value) if isinstance(value, str) else None


def close_batches(db: DbSession, batch_ids: set[UUID], now: datetime) -> None:
    """Mark a batch done once nothing in it is still pending."""
    for batch_id in batch_ids:
        batch = db.get(ImportBatch, batch_id)
        stmt = (
            select(func.count())
            .select_from(ImportRow)
            .where(
                ImportRow.batch_id == batch_id,
                ImportRow.status == "pending",
            )
        )
        if batch is not None and batch.status == "open" and int(db.scalar(stmt) or 0) == 0:
            batch.status = "done"
            batch.done_at = now


def _audit(db: DbSession, txn_id: UUID, user_id: UUID, row: ImportRow) -> None:
    """Record who confirmed the line. The diff holds the hash, not the description."""
    digest = "" if row.proposal_hash is None else row.proposal_hash.hex()
    db.add(
        AuditLog(
            user_id=user_id,
            entity="txn",
            entity_id=txn_id,
            action="confirm",
            diff={"proposal_hash": digest, "row_id": str(row.id)},
        )
    )


def _plain(status: int, code: str) -> Verdict:
    """A refusal without an extra document.

    Returns:
        The verdict.
    """
    return Verdict(status, code, {})


def _scope_id(db: DbSession, code: str) -> UUID | None:
    """Resolve a scope code.

    Returns:
        The id, or None.
    """
    return db.scalars(select(Scope.id).where(Scope.code == code)).first()


def _category_id(db: DbSession, code: str) -> UUID | None:
    """Resolve a category code.

    Returns:
        The id, or None.
    """
    return db.scalars(select(Category.id).where(Category.code == code)).first()


def _subcategory_id(db: DbSession, category_id: UUID, code: str | None) -> UUID | None:
    """Resolve a subcategory code inside one category.

    Returns:
        The id, or None when the code was omitted or unknown.
    """
    if code is None:
        return None
    stmt = select(Subcategory.id).where(
        Subcategory.category_id == category_id,
        Subcategory.code == code,
    )
    return db.scalars(stmt).first()


def _tag_ids(db: DbSession, names: list[str]) -> list[UUID] | None:
    """Resolve tag names.

    Returns:
        The ids, or None when a name is unknown.
    """
    found: list[UUID] = []
    for name in names:
        tag_id = db.scalars(select(Tag.id).where(Tag.name == name)).first()
        if tag_id is None:
            return None
        found.append(tag_id)
    return found


def _text(row: ImportRow) -> _Text | None:
    """Read the text fields of a staged line.

    Returns:
        The words, or None when one is missing.
    """
    parsed = row.parsed
    keys = ("description", "description_norm", "merchant_key", "txn_type", "currency")
    values = [parsed.get(key) for key in keys]
    if any(not isinstance(item, str) for item in values):
        return None
    return _Text(str(values[0]), str(values[1]), str(values[2]), str(values[3]), str(values[4]))


def _amounts(row: ImportRow) -> _Amounts | None:
    """Read the dates and amounts of a staged line.

    Returns:
        The amounts, or None when a date is missing.
    """
    parsed = row.parsed
    booking = day_of(parsed.get("booking_date"))
    value = day_of(parsed.get("value_date"))
    amount = parsed.get("amount_minor")
    balance = parsed.get("balance_after_minor")
    if booking is None or value is None or isinstance(amount, bool) or not isinstance(amount, int):
        return None
    if isinstance(balance, bool) or not isinstance(balance, int):
        return _Amounts(booking, value, amount, None)
    return _Amounts(booking, value, amount, balance)


def _amount(row: ImportRow) -> int:
    """Return the line amount used to check the split.

    Returns:
        The minor units, or zero when the document has none.
    """
    value = row.parsed.get("amount_minor")
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value
