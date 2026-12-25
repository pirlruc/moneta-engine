"""Register legacy bank lines and stage the rows that fall after cut-over."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.queue import enqueue
from moneta.migration.counts import ApplyCounts, line_exists
from moneta.migration.curate import scope_role
from moneta.migration.extras import apply_rest
from moneta.migration.groups import group_rows, split_cutoff
from moneta.migration.subset import Part, matching_subset
from moneta.models import (
    Account,
    Allocation,
    AllocationTag,
    Category,
    LegacyLabelMap,
    LegacyOverlap,
    Scope,
    Txn,
)
from moneta_contracts.legacy import LegacyContaRow, LegacyWorkbook
from moneta_contracts.statements import ParsedLine
from moneta_ingest.fingerprint import occurrences, row_fingerprint
from moneta_ingest.normalize import classify_type, description_norm, merchant_key


def apply_book(
    db: DbSession,
    book: LegacyWorkbook,
    cutoff: date | None,
    user_id: UUID,
    now: datetime,
) -> ApplyCounts:
    """Register bank rows dated on or before the cutoff and stage the rest.

    The caller has already written the label map. Lines are `legacy` and
    confirmed by `user_id`. A second run skips a fingerprint it already stored.

    Returns:
        The counts.
    """
    account = _account(db)
    pending = _pending(book, cutoff)
    staged, already = _hold(db, book, cutoff)
    registered, skipped = _write(db, account, pending, user_id, now)
    rest = apply_rest(db, book, cutoff, user_id, now)
    total = registered + rest.registered
    if total:
        enqueue(db, "retrain_model", {"source": "legacy"}, now)
    return ApplyCounts(
        total,
        staged + rest.overlap,
        skipped + already + rest.skipped,
        rest.unlinked,
    )


def matching_rows(
    db: DbSession,
    value_date: date,
    norm: str,
    amount_minor: int,
) -> tuple[LegacyOverlap, ...] | None:
    """Find a subset of staged rows that sums to one new line.

    At most eight rows of the same day and description are searched. Nothing
    is deleted.

    Returns:
        The rows, or None when nothing sums to the amount.
    """
    stmt = (
        select(LegacyOverlap)
        .where(
            LegacyOverlap.value_date == value_date,
            LegacyOverlap.description_norm == norm,
            LegacyOverlap.claimed_txn_id.is_(None),
        )
        .order_by(LegacyOverlap.row_no, LegacyOverlap.amount_minor)
    )
    return summing_rows(tuple(db.scalars(stmt).all()), amount_minor)


def summing_rows(
    rows: tuple[LegacyOverlap, ...],
    amount_minor: int,
) -> tuple[LegacyOverlap, ...] | None:
    """Choose the rows of one day and description that sum to a line.

    Returns:
        Them, or None when nothing sums to the amount.
    """
    parts = tuple(Part(row.row_no, row.amount_minor) for row in rows)
    chosen = matching_subset(parts, amount_minor)
    if chosen is None:
        return None
    return _take(rows, chosen)


def claim(
    db: DbSession,
    value_date: date,
    norm: str,
    amount_minor: int,
    txn_id: UUID,
) -> tuple[LegacyOverlap, ...] | None:
    """Mark a subset of staged rows that sums to one registered line as claimed by it.

    A revert of the line frees them: the column empties when the line is deleted.

    Returns:
        The rows that were claimed, or None when nothing sums to the amount.
    """
    matched = matching_rows(db, value_date, norm, amount_minor)
    if matched is None:
        return None
    for row in matched:
        row.claimed_txn_id = txn_id
    db.flush()
    return matched


def _pending(
    book: LegacyWorkbook,
    cutoff: date | None,
) -> tuple[tuple[LegacyContaRow, ...], ...]:
    """Return the groups that still have a row to register.

    Returns:
        The groups.
    """
    kept: list[tuple[LegacyContaRow, ...]] = []
    for group in group_rows(book.conta):
        stay, _later = split_cutoff(group, cutoff)
        if stay:
            kept.append(stay)
    return tuple(kept)


def _hold(db: DbSession, book: LegacyWorkbook, cutoff: date | None) -> tuple[int, int]:
    """Stage every row dated after the cutoff.

    Returns:
        How many rows were inserted, and how many were already staged.
    """
    added = 0
    skipped = 0
    for group in group_rows(book.conta):
        _stay, later = split_cutoff(group, cutoff)
        fresh, old = _stage(db, later)
        added += fresh
        skipped += old
    return added, skipped


def _stage(db: DbSession, rows: Sequence[LegacyContaRow]) -> tuple[int, int]:
    """Insert overlap rows that are not already stored.

    Returns:
        How many were inserted, and how many were already stored.
    """
    added = 0
    skipped = 0
    for row in rows:
        if _overlap_exists(db, row):
            skipped += 1
            continue
        db.add(_overlap(row))
        added += 1
    return added, skipped


def _write(
    db: DbSession,
    account: Account,
    pending: Sequence[tuple[LegacyContaRow, ...]],
    user_id: UUID,
    now: datetime,
) -> tuple[int, int]:
    """Insert one ledger line per group that is not already stored.

    Returns:
        How many lines were inserted, and how many were already stored.
    """
    prints = tuple(_fingerprint(account.id, rows) for rows in pending)
    ranks = occurrences(prints)
    registered = 0
    skipped = 0
    paired = zip(pending, prints, ranks, strict=True)
    for rows, digest, rank in paired:
        if _seen(db, account.id, digest, rank):
            skipped += 1
            continue
        _insert(db, _Draft(account, tuple(rows), digest, rank, user_id, now))
        registered += 1
    return registered, skipped


@dataclass(frozen=True)
class _Draft:
    """One grouped line waiting to be inserted."""

    account: Account
    rows: tuple[LegacyContaRow, ...]
    digest: bytes
    rank: int
    user_id: UUID
    now: datetime


def _insert(db: DbSession, draft: _Draft) -> None:
    """Insert one legacy line and one allocation per source row."""
    txn = _txn(draft)
    db.add(txn)
    db.flush()
    for position, row in enumerate(draft.rows):
        _allocation(db, txn.id, position, row)


def _txn(draft: _Draft) -> Txn:
    """Build the ledger line for a group.

    Returns:
        The unsaved line.
    """
    first = draft.rows[0]
    total = sum(row.amount_minor for row in draft.rows)
    norm = description_norm(first.description)
    kind = classify_type(norm, total)
    key, _reference = merchant_key(norm, kind, total)
    return Txn(
        account_id=draft.account.id,
        booking_date=first.booking_date,
        value_date=first.value_date,
        description_raw=first.description,
        description_norm=norm,
        merchant_key=key,
        txn_type=kind.value,
        amount_minor=total,
        currency="EUR",
        fingerprint=draft.digest,
        occurrence=draft.rank,
        confirmed_by=draft.user_id,
        confirmed_at=draft.now,
        legacy=True,
    )


def _allocation(db: DbSession, txn_id: UUID, position: int, row: LegacyContaRow) -> None:
    """Insert one part and its tags."""
    subcategory_id, tags = _labels(db, row)
    created = Allocation(
        txn_id=txn_id,
        position=position,
        amount_minor=row.amount_minor,
        scope_id=_scope_id(db, row.scope),
        category_id=_category_id(db, row.category),
        subcategory_id=subcategory_id,
        source="legacy",
    )
    db.add(created)
    db.flush()
    for tag_id in tags:
        db.add(AllocationTag(allocation_id=created.id, tag_id=tag_id))


def _labels(db: DbSession, row: LegacyContaRow) -> tuple[UUID | None, tuple[UUID, ...]]:
    """Return the mapped subcategory and tags.

    Returns:
        The subcategory id and tag ids. A missing detail or a cleared map
        contributes neither.
    """
    if row.detail is None:
        return None, ()
    mapped = db.scalars(
        select(LegacyLabelMap).where(
            LegacyLabelMap.legacy_category == row.category,
            LegacyLabelMap.legacy_label == row.detail,
        )
    ).one()
    if mapped.subcategory_id is None:
        return None, ()
    return mapped.subcategory_id, tuple(mapped.tag_ids)


def _account(db: DbSession) -> Account:
    """Return the checking account, creating it when it is missing.

    Returns:
        The account.
    """
    found = db.scalars(select(Account).where(Account.name == "Bankinter")).first()
    if found is not None:
        return found
    created = Account(name="Bankinter", kind="checking", institution="Bankinter", currency="EUR")
    db.add(created)
    db.flush()
    return created


def _scope_id(db: DbSession, label: str) -> UUID:
    """Return the scope id for a workbook scope label.

    Returns:
        The id.
    """
    if scope_role(label) == "joint":
        stmt = select(Scope.id).where(Scope.code == "joint")
    else:
        stmt = select(Scope.id).where(Scope.legacy_label == label)
    return db.scalars(stmt).one()


def _category_id(db: DbSession, name: str) -> UUID:
    """Return the category id for a legacy category name.

    Returns:
        The id.
    """
    stmt = select(Category.id).where(Category.legacy_name == name)
    return db.scalars(stmt).one()


def _fingerprint(account_id: UUID, rows: Sequence[LegacyContaRow]) -> bytes:
    """Hash the summed line. The balance is empty.

    Returns:
        The digest.
    """
    first = rows[0]
    line = ParsedLine(
        row_no=1,
        booking_date=first.booking_date,
        value_date=first.value_date,
        description=first.description,
        amount_minor=sum(row.amount_minor for row in rows),
        currency="EUR",
    )
    return row_fingerprint(str(account_id), line, description_norm(first.description))


def _seen(db: DbSession, account_id: UUID, digest: bytes, rank: int) -> bool:
    """Return whether this fingerprint and occurrence are already registered.

    Returns:
        True when that line exists.
    """
    return line_exists(db, account_id, digest, rank)


def _overlap_exists(db: DbSession, row: LegacyContaRow) -> bool:
    """Return whether this sheet row is already staged.

    Returns:
        True when the source, row number, and amount are stored.
    """
    stmt = select(LegacyOverlap.id).where(
        LegacyOverlap.source == "conta",
        LegacyOverlap.row_no == row.row_no,
        LegacyOverlap.amount_minor == row.amount_minor,
    )
    return db.scalars(stmt).first() is not None


def _overlap(row: LegacyContaRow) -> LegacyOverlap:
    """Build one staged row.

    Returns:
        The row.
    """
    return LegacyOverlap(
        value_date=row.value_date,
        description_norm=description_norm(row.description),
        amount_minor=row.amount_minor,
        legacy_category=row.category,
        legacy_label=row.detail,
        scope_label=row.scope,
        row_no=row.row_no,
        source="conta",
    )


def _take(rows: Sequence[LegacyOverlap], chosen: Sequence[Part]) -> tuple[LegacyOverlap, ...]:
    """Return the stored rows that the subset named.

    Returns:
        The rows, in sheet order.
    """
    pending = list(chosen)
    matched: list[LegacyOverlap] = []
    for row in rows:
        part = Part(row.row_no, row.amount_minor)
        if part in pending:
            pending.remove(part)
            matched.append(row)
    return tuple(matched)
