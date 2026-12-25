"""Register legacy bank lines and stage the rows that fall after cut-over."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.jobs.queue import enqueue
from moneta.migration.counts import ApplyCounts
from moneta.migration.extras import Actor, apply_rest
from moneta.migration.groups import group_rows, split_cutoff
from moneta.migration.lookup import Batch, Lookup, load
from moneta.migration.subset import Part, matching_subset
from moneta.models import Account, Allocation, LegacyOverlap, Txn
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
    The database is read once, not once per row.

    Returns:
        The counts.
    """
    account_id = _account(db).id
    found = load(db)
    batch = Batch()
    staged, already = _hold(book, cutoff, found, batch)
    writer = _Writer(account_id, user_id, now, found, batch)
    registered, skipped = _write(writer, _pending(book, cutoff))
    batch.save(db)
    rest = apply_rest(db, book, Actor(user_id, now, cutoff), found)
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
    rows = tuple(db.scalars(stmt).all())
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


def _hold(
    book: LegacyWorkbook,
    cutoff: date | None,
    found: Lookup,
    batch: Batch,
) -> tuple[int, int]:
    """Stage every row dated after the cutoff.

    Returns:
        How many rows are new, and how many were already staged.
    """
    later = tuple(row for group in group_rows(book.conta) for row in split_cutoff(group, cutoff)[1])
    fresh = tuple(
        row for row in later if ("conta", row.row_no, row.amount_minor) not in found.staged
    )
    batch.staged.extend(_overlap(row) for row in fresh)
    return len(fresh), len(later) - len(fresh)


@dataclass(frozen=True)
class _Writer:
    """What every bank line of one run shares."""

    account_id: UUID
    user_id: UUID
    now: datetime
    found: Lookup
    batch: Batch


def _write(
    writer: _Writer,
    pending: Sequence[tuple[LegacyContaRow, ...]],
) -> tuple[int, int]:
    """Add one ledger line per group that is not already stored.

    Returns:
        How many lines are new, and how many were already stored.
    """
    prints = tuple(_fingerprint(writer.account_id, rows) for rows in pending)
    ranks = occurrences(prints)
    skipped = 0
    for rows, digest, rank in zip(pending, prints, ranks, strict=True):
        if (writer.account_id, digest, rank) in writer.found.stored:
            skipped += 1
            continue
        _insert(writer, rows, digest, rank)
    return len(pending) - skipped, skipped


def _insert(
    writer: _Writer,
    rows: tuple[LegacyContaRow, ...],
    digest: bytes,
    rank: int,
) -> None:
    """Add one legacy line and one allocation per source row."""
    txn = _txn(writer, rows, digest, rank)
    writer.batch.lines.append(txn)
    for position, row in enumerate(rows):
        subcategory_id, tags = _labels(writer.found, row)
        part = Allocation(
            txn_id=txn.id,
            position=position,
            amount_minor=row.amount_minor,
            scope_id=writer.found.scope(row.scope),
            category_id=writer.found.categories[row.category],
            subcategory_id=subcategory_id,
            source="legacy",
        )
        writer.batch.part(part, tags)


def _txn(writer: _Writer, rows: tuple[LegacyContaRow, ...], digest: bytes, rank: int) -> Txn:
    """Build the ledger line for a group.

    Returns:
        The unsaved line.
    """
    first = rows[0]
    total = sum(row.amount_minor for row in rows)
    norm = description_norm(first.description)
    kind = classify_type(norm, total)
    key, _reference = merchant_key(norm, kind, total)
    return Txn(
        id=uuid4(),
        account_id=writer.account_id,
        booking_date=first.booking_date,
        value_date=first.value_date,
        description_raw=first.description,
        description_norm=norm,
        merchant_key=key,
        txn_type=kind.value,
        amount_minor=total,
        currency="EUR",
        fingerprint=digest,
        occurrence=rank,
        confirmed_by=writer.user_id,
        confirmed_at=writer.now,
        legacy=True,
    )


def _labels(found: Lookup, row: LegacyContaRow) -> tuple[UUID | None, tuple[UUID, ...]]:
    """Return the mapped subcategory and tags.

    Returns:
        The subcategory id and tag ids. A missing detail or a cleared map
        contributes neither.
    """
    if row.detail is None:
        return None, ()
    subcategory_id, tags = found.maps[row.category, row.detail]
    if subcategory_id is None:
        return None, ()
    return subcategory_id, tags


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
