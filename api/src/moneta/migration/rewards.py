"""Register legacy cashback rows and the reference figures of the settlement sheet."""

from collections import Counter
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.migration.counts import ApplyCounts
from moneta.migration.curate import scope_role, subcategory_code
from moneta.migration.lookup import insert_all
from moneta.migration.routes import routed
from moneta.models import (
    Account,
    CashbackEntry,
    CashbackProgram,
    HouseholdMember,
    ReferenceIncome,
    Scope,
    SettlementAdjustment,
    Txn,
)
from moneta_contracts.legacy import LegacyAdjustment, LegacyCashbackRow, LegacyWorkbook
from moneta_ingest.normalize import classify_type, description_norm, merchant_key

_EPOCH = date(2000, 1, 1)
_CETELEM = "cetelem"


@dataclass
class _Tally:
    """Running counts."""

    registered: int = 0
    skipped: int = 0


def apply_rewards(db: DbSession, book: LegacyWorkbook) -> ApplyCounts:
    """Store programme rows, reference income, and dated adjustments.

    Returns:
        How many were stored and how many were already there or had no pair.
    """
    tally = _Tally()
    _cashback(db, book, tally)
    _adjustments(db, book, tally)
    db.flush()
    return ApplyCounts(tally.registered, 0, tally.skipped)


def _cashback(db: DbSession, book: LegacyWorkbook, tally: _Tally) -> None:
    """Store programme rows. Only the live card programme is active.

    Two equal rows are two purchases, so stored rows are counted and not only found.
    """
    programmes = {name: _programme(db, name) for name in {row.programme for row in book.cashback}}
    if not programmes:
        return
    stored = _stored(db)
    lines = _card_lines(db, programmes)
    entries: list[CashbackEntry] = []
    for row in book.cashback:
        programme = programmes[row.programme]
        merchant = routed(row.description)[1]
        key = (programme.id, row.booking_date, merchant, row.cashback_minor)
        if stored[key] > 0:
            stored[key] -= 1
            tally.skipped += 1
            continue
        entries.append(
            CashbackEntry(
                program_id=programme.id,
                txn_id=_match(lines, programme, row, merchant),
                entry_date=row.booking_date,
                merchant=merchant,
                base_minor=row.amount_minor,
                cashback_minor=row.cashback_minor,
                source="legacy",
            )
        )
        tally.registered += 1
    insert_all(db, entries)


def _programme(db: DbSession, name: str) -> CashbackProgram:
    """Return the programme, creating it when it is missing.

    Returns:
        The programme. Only Cetelem is active.
    """
    code = subcategory_code(name)
    found = db.scalars(select(CashbackProgram).where(CashbackProgram.code == code)).first()
    if found is not None:
        return found
    created = CashbackProgram(
        code=code,
        name=name,
        active=code == _CETELEM,
        account_id=_live_card(db) if code == _CETELEM else None,
    )
    db.add(created)
    db.flush()
    return created


def _live_card(db: DbSession) -> UUID:
    """Return the live card account, creating it when it is missing.

    Returns:
        The account id.
    """
    found = db.scalars(select(Account).where(Account.name == "Cetelem")).first()
    if found is None:
        found = Account(name="Cetelem", kind="credit_card", institution="Cetelem", currency="EUR")
        db.add(found)
        db.flush()
    return found.id


def _stored(db: DbSession) -> Counter[tuple[UUID, date, str | None, int]]:
    """Count the stored cashback rows.

    Returns:
        How many rows carry each programme, day, merchant, and cashback.
    """
    stmt = select(
        CashbackEntry.program_id,
        CashbackEntry.entry_date,
        CashbackEntry.merchant,
        CashbackEntry.cashback_minor,
    )
    return Counter((program, day, name, back) for program, day, name, back in db.execute(stmt))


def _card_lines(
    db: DbSession, programmes: dict[str, CashbackProgram]
) -> dict[tuple[UUID, date, str, int], UUID]:
    """Index the lines of the programme accounts.

    Returns:
        Line ids by account, day, merchant key, and amount.
    """
    accounts = [item.account_id for item in programmes.values() if item.account_id]
    stmt = select(Txn.account_id, Txn.value_date, Txn.merchant_key, Txn.amount_minor, Txn.id)
    rows = db.execute(stmt.where(Txn.account_id.in_(accounts)))
    return {(account, day, key, amount): found for account, day, key, amount, found in rows}


def _match(
    lines: dict[tuple[UUID, date, str, int], UUID],
    programme: CashbackProgram,
    row: LegacyCashbackRow,
    merchant: str,
) -> UUID | None:
    """Return the purchase of the same day, merchant, and amount.

    Returns:
        The line id, or None.
    """
    if programme.account_id is None:
        return None
    norm = description_norm(merchant)
    amount = -row.amount_minor
    key, _reference = merchant_key(norm, classify_type(norm, amount), amount)
    return lines.get((programme.account_id, row.booking_date, key, amount))


def _adjustments(db: DbSession, book: LegacyWorkbook, tally: _Tally) -> None:
    """Store a dated label as a settlement and an undated label as income."""
    if not book.adjustments:
        return
    pair = _pair(db, book)
    for row in book.adjustments:
        day = row.booking_date
        if day is None:
            _income(db, book, row, tally)
            continue
        if pair is None or _adjustment_exists(db, row):
            tally.skipped += 1
            continue
        db.add(_adjustment(row, pair, day))
        tally.registered += 1


def _income(db: DbSession, book: LegacyWorkbook, row: LegacyAdjustment, tally: _Tally) -> None:
    """Store one monthly reference figure."""
    start = _EPOCH if book.start_date is None else book.start_date
    if _income_exists(db, row, start):
        tally.skipped += 1
        return
    db.add(
        ReferenceIncome(
            label=row.label,
            monthly_minor=row.amount_minor,
            months_per_year=14,
            valid_from=start,
        )
    )
    tally.registered += 1


def _pair(db: DbSession, book: LegacyWorkbook) -> tuple[UUID, UUID] | None:
    """Return the two personal members named by this workbook.

    Returns:
        The payer and the payee, or None when the workbook does not name two.
    """
    labels = tuple(label for label in book.scopes if scope_role(label) == "personal")
    if len(labels) != 2:
        return None
    stmt = (
        select(HouseholdMember.id)
        .join(Scope, Scope.member_id == HouseholdMember.id)
        .where(Scope.legacy_label.in_(labels))
        .order_by(HouseholdMember.id)
    )
    ids = tuple(db.scalars(stmt))
    return ids[0], ids[1]


def _adjustment(row: LegacyAdjustment, pair: tuple[UUID, UUID], day: date) -> SettlementAdjustment:
    """Build one settlement row.

    Returns:
        The unsaved row.
    """
    return SettlementAdjustment(
        entry_date=day,
        label=row.label,
        amount_minor=row.amount_minor,
        payer_member_id=pair[0],
        payee_member_id=pair[1],
    )


def _adjustment_exists(db: DbSession, row: LegacyAdjustment) -> bool:
    """Return whether this dated adjustment is already stored.

    Returns:
        True when the label, day, and amount match.
    """
    stmt = select(SettlementAdjustment.id).where(
        SettlementAdjustment.label == row.label,
        SettlementAdjustment.entry_date == row.booking_date,
        SettlementAdjustment.amount_minor == row.amount_minor,
    )
    return db.scalars(stmt).first() is not None


def _income_exists(db: DbSession, row: LegacyAdjustment, start: date) -> bool:
    """Return whether this reference income is already stored.

    Returns:
        True when the label, amount, and start match.
    """
    stmt = select(ReferenceIncome.id).where(
        ReferenceIncome.label == row.label,
        ReferenceIncome.monthly_minor == row.amount_minor,
        ReferenceIncome.valid_from == start,
    )
    return db.scalars(stmt).first() is not None
