"""Register legacy cash, card, cashback, and adjustment rows."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.migration.counts import ApplyCounts, line_exists
from moneta.migration.curate import scope_role, subcategory_code
from moneta.models import (
    Account,
    Allocation,
    CashbackEntry,
    CashbackProgram,
    Category,
    HouseholdMember,
    LegacyOverlap,
    ReferenceIncome,
    Scope,
    SettlementAdjustment,
    Txn,
    TxnLink,
)
from moneta_contracts.legacy import (
    LegacyAdjustment,
    LegacyCashbackRow,
    LegacySpendRow,
    LegacyWorkbook,
)
from moneta_contracts.statements import ParsedLine
from moneta_ingest.fingerprint import occurrences, row_fingerprint
from moneta_ingest.normalize import classify_type, description_norm, merchant_key

_EPOCH = date(2000, 1, 1)
_CETELEM = "cetelem"
_WITHDRAWAL = "Despesas Levantamento"
_SETTLEMENT = "Despesas Cartão Crédito"
_Chooser = Callable[[LegacySpendRow], Account]


@dataclass
class _Tally:
    """Running counts for one apply of the extra tables."""

    registered: int = 0
    overlap: int = 0
    skipped: int = 0
    unlinked: int = 0


@dataclass(frozen=True)
class _Line:
    """One spend row ready to insert."""

    account: Account
    row: LegacySpendRow
    amount_minor: int
    category: str
    digest: bytes
    rank: int


@dataclass(frozen=True)
class _Pass:
    """The cutoff and the table being written."""

    cutoff: date | None
    source: str
    tally: _Tally


def apply_rest(
    db: DbSession,
    book: LegacyWorkbook,
    cutoff: date | None,
    user_id: UUID,
    now: datetime,
) -> ApplyCounts:
    """Register the cash, card, cashback, and adjustment tables.

    A cash or card row after the cutoff is staged. A card line links to the
    bank settlement on the same value date when that row is still free.

    Returns:
        The counts for these tables. Bank lines are not included.
    """
    tally = _Tally()
    _cash(db, book, user_id, now, _Pass(cutoff, "levantamento", tally))
    _cards(db, book, user_id, now, _Pass(cutoff, "cartao", tally))
    _cashback(db, book, tally)
    _adjustments(db, book, tally)
    return ApplyCounts(tally.registered, tally.overlap, tally.skipped, tally.unlinked)


def _cash(db: DbSession, book: LegacyWorkbook, user_id: UUID, now: datetime, job: _Pass) -> None:
    """Register withdrawals. A positive amount is stored as a negative line."""
    prepared = _prepare(db, book.levantamento, _chooser(db), job)
    _insert_many(db, prepared, user_id, now, job.tally)


def _cards(db: DbSession, book: LegacyWorkbook, user_id: UUID, now: datetime, job: _Pass) -> None:
    """Register closed-card lines and link each one to a free bank settlement."""
    barclays = _account(db, "Barclays", "credit_card", closed=True)
    prepared = _prepare(db, book.cartao, lambda _row: barclays, job)
    saved = _insert_many(db, prepared, user_id, now, job.tally)
    for txn, row in saved:
        _link_card(db, txn, row, job.tally)


def _prepare(
    db: DbSession,
    rows: Sequence[LegacySpendRow],
    choose: _Chooser,
    job: _Pass,
) -> tuple[_Line, ...]:
    """Keep rows on or before the cutoff that are not already stored.

    Returns:
        The lines, ranked when one fingerprint occurs more than once.
    """
    chosen = _kept(db, rows, choose, job)
    ranks = occurrences(tuple(item.digest for item in chosen))
    paired = zip(chosen, ranks, strict=True)
    return tuple(_ranked(item, rank) for item, rank in paired)


def _kept(
    db: DbSession,
    rows: Sequence[LegacySpendRow],
    choose: _Chooser,
    job: _Pass,
) -> tuple[_Line, ...]:
    """Stage rows after the cutoff and return the rest.

    Returns:
        The lines, still with occurrence 0.
    """
    kept: list[_Line] = []
    for row in rows:
        if _later(job.cutoff, row.booking_date):
            _stage(db, row, job.source, job.tally)
            continue
        built = _build(choose(row), row, job.source)
        if built is None:
            job.tally.skipped += 1
            continue
        kept.append(built)
    return tuple(kept)


def _build(account: Account, row: LegacySpendRow, source: str) -> _Line | None:
    """Return one line, flipping a positive withdrawal.

    Returns:
        None when a card row has no category.
    """
    amount = row.amount_minor
    category = row.category
    if source == "levantamento":
        amount = _negative(amount)
        category = _WITHDRAWAL if _routed(row.category) or row.category is None else row.category
    if category is None:
        return None
    return _line(account, row, amount, category)


def _insert_many(
    db: DbSession,
    lines: Sequence[_Line],
    user_id: UUID,
    now: datetime,
    tally: _Tally,
) -> tuple[tuple[Txn, LegacySpendRow], ...]:
    """Insert each line that is not already stored.

    Returns:
        The inserted lines, in order.
    """
    saved: list[tuple[Txn, LegacySpendRow]] = []
    for item in lines:
        if line_exists(db, item.account.id, item.digest, item.rank):
            tally.skipped += 1
            continue
        txn = _txn(item, user_id, now)
        db.add(txn)
        db.flush()
        _part(db, txn.id, item)
        tally.registered += 1
        saved.append((txn, item.row))
    return tuple(saved)


def _link_card(db: DbSession, txn: Txn, row: LegacySpendRow, tally: _Tally) -> None:
    """Link a card line to the bank settlement, or count the miss."""
    bank = None if row.settlement_date is None else _settlement(db, row.settlement_date)
    if bank is None:
        tally.unlinked += 1
        return
    db.add(
        TxnLink(
            from_txn_id=bank.id,
            to_txn_id=txn.id,
            link_type="card_settlement",
            created_by="auto",
        )
    )


def _cashback(db: DbSession, book: LegacyWorkbook, tally: _Tally) -> None:
    """Store programme rows. Only the live card programme is active."""
    for row in book.cashback:
        programme = _programme(db, row.programme)
        if _cashback_exists(db, programme.id, row):
            tally.skipped += 1
            continue
        db.add(_entry(db, programme, row))
        tally.registered += 1


def _adjustments(db: DbSession, book: LegacyWorkbook, tally: _Tally) -> None:
    """Store a dated label as a settlement and an undated label as income."""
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


def _chooser(db: DbSession) -> _Chooser:
    """Return the account picker for a withdrawal category.

    Returns:
        The picker.
    """

    def choose(row: LegacySpendRow) -> Account:
        """Return the account a withdrawal category names.

        Returns:
            The account.
        """
        name = _destination(row.category)
        kind = "cash" if name == "Cash" else "credit_card"
        return _account(db, name, kind, closed=name == "Plutus")

    return choose


def _destination(category: str | None) -> str:
    """Return the account name for a withdrawal category.

    Returns:
        Cetelem, Plutus, or Cash.
    """
    if category is not None and category.startswith("Cetelem -"):
        return "Cetelem"
    if category is not None and category.startswith("Plutus -"):
        return "Plutus"
    return "Cash"


def _routed(category: str | None) -> bool:
    """Return whether the category names an account.

    Returns:
        True for a Cetelem or Plutus label.
    """
    return _destination(category) != "Cash"


def _negative(amount: int) -> int:
    """Return a withdrawal amount as a debit.

    Returns:
        The negative amount. A negative or zero amount is unchanged.
    """
    if amount > 0:
        return -amount
    return amount


def _account(db: DbSession, name: str, kind: str, *, closed: bool) -> Account:
    """Return a named account, creating it when it is missing.

    Returns:
        The account.
    """
    found = db.scalars(select(Account).where(Account.name == name)).first()
    if found is not None:
        return found
    created = Account(
        name=name,
        kind=kind,
        institution=name,
        currency="EUR",
        closed_on=_EPOCH if closed else None,
    )
    db.add(created)
    db.flush()
    return created


def _line(account: Account, row: LegacySpendRow, amount: int, category: str) -> _Line:
    """Build one unsaved line. The balance in the fingerprint is empty.

    Returns:
        The line.
    """
    return _Line(account, row, amount, category, _digest(account.id, row, amount), 0)


def _ranked(item: _Line, rank: int) -> _Line:
    """Copy a line with its occurrence.

    Returns:
        The ranked line.
    """
    return _Line(item.account, item.row, item.amount_minor, item.category, item.digest, rank)


def _txn(item: _Line, user_id: UUID, now: datetime) -> Txn:
    """Build the ledger line.

    Returns:
        The unsaved line.
    """
    norm = description_norm(item.row.description)
    kind = classify_type(norm, item.amount_minor)
    key, _reference = merchant_key(norm, kind, item.amount_minor)
    return Txn(
        account_id=item.account.id,
        booking_date=item.row.booking_date,
        value_date=item.row.booking_date,
        description_raw=item.row.description,
        description_norm=norm,
        merchant_key=key,
        txn_type=kind.value,
        amount_minor=item.amount_minor,
        currency="EUR",
        fingerprint=item.digest,
        occurrence=item.rank,
        confirmed_by=user_id,
        confirmed_at=now,
        legacy=True,
    )


def _part(db: DbSession, txn_id: UUID, item: _Line) -> None:
    """Insert the single legacy part of a spend line."""
    db.add(
        Allocation(
            txn_id=txn_id,
            position=0,
            amount_minor=item.amount_minor,
            scope_id=_joint(db),
            category_id=_category(db, item.category),
            source="legacy",
        )
    )


def _settlement(db: DbSession, day: date) -> Txn | None:
    """Return a bank line of that value date that is not already a card settlement.

    Returns:
        The line, or None.
    """
    stmt = (
        select(Txn)
        .join(Allocation, Allocation.txn_id == Txn.id)
        .join(Category, Category.id == Allocation.category_id)
        .where(Txn.value_date == day, Category.legacy_name == _SETTLEMENT)
        .order_by(Txn.id)
    )
    for txn in db.scalars(stmt):
        if _free(db, txn.id):
            return txn
    return None


def _free(db: DbSession, txn_id: UUID) -> bool:
    """Return whether this bank line has no card-settlement link yet.

    Returns:
        True when the link is still available.
    """
    stmt = select(TxnLink.id).where(
        TxnLink.from_txn_id == txn_id,
        TxnLink.link_type == "card_settlement",
    )
    return db.scalars(stmt).first() is None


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
        account_id=_cetelem(db).id if code == _CETELEM else None,
    )
    db.add(created)
    db.flush()
    return created


def _entry(db: DbSession, programme: CashbackProgram, row: LegacyCashbackRow) -> CashbackEntry:
    """Build one legacy cashback row, linked when a line matches it.

    Returns:
        The unsaved entry.
    """
    return CashbackEntry(
        program_id=programme.id,
        txn_id=_match(db, programme, row),
        entry_date=row.booking_date,
        merchant=row.description,
        base_minor=row.amount_minor,
        cashback_minor=row.cashback_minor,
        source="legacy",
    )


def _match(db: DbSession, programme: CashbackProgram, row: LegacyCashbackRow) -> UUID | None:
    """Return a line on the programme account with the same day, merchant, and amount.

    Returns:
        The line id, or None.
    """
    if programme.account_id is None:
        return None
    norm = description_norm(row.description)
    kind = classify_type(norm, row.amount_minor)
    key, _reference = merchant_key(norm, kind, row.amount_minor)
    stmt = select(Txn.id).where(
        Txn.account_id == programme.account_id,
        Txn.value_date == row.booking_date,
        Txn.merchant_key == key,
        Txn.amount_minor == row.amount_minor,
    )
    return db.scalars(stmt).first()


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


def _stage(db: DbSession, row: LegacySpendRow, source: str, tally: _Tally) -> None:
    """Insert one overlap row, or count it when it is already staged."""
    if _overlap_exists(db, row, source):
        tally.skipped += 1
        return
    db.add(_overlap(row, source))
    tally.overlap += 1


def _later(cutoff: date | None, day: date) -> bool:
    """Return whether the day is strictly after the cutoff.

    Returns:
        False when there is no cutoff.
    """
    if cutoff is None:
        return False
    return day > cutoff


def _digest(account_id: UUID, row: LegacySpendRow, amount: int) -> bytes:
    """Hash one spend line. The balance is empty.

    Returns:
        The digest.
    """
    line = ParsedLine(
        row_no=row.row_no,
        booking_date=row.booking_date,
        value_date=row.booking_date,
        description=row.description,
        amount_minor=amount,
        currency="EUR",
    )
    return row_fingerprint(str(account_id), line, description_norm(row.description))


def _joint(db: DbSession) -> UUID:
    """Return the joint scope id.

    Returns:
        The id.
    """
    return db.scalars(select(Scope.id).where(Scope.code == "joint")).one()


def _category(db: DbSession, name: str) -> UUID:
    """Return the category id for a legacy name.

    Returns:
        The id.
    """
    stmt = select(Category.id).where(Category.legacy_name == name)
    return db.scalars(stmt).one()


def _cetelem(db: DbSession) -> Account:
    """Return the live card account.

    Returns:
        The account.
    """
    return _account(db, "Cetelem", "credit_card", closed=False)


def _overlap_exists(db: DbSession, row: LegacySpendRow, source: str) -> bool:
    """Return whether this sheet row is already staged.

    Returns:
        True when the source, row number, and amount are stored.
    """
    stmt = select(LegacyOverlap.id).where(
        LegacyOverlap.source == source,
        LegacyOverlap.row_no == row.row_no,
        LegacyOverlap.amount_minor == row.amount_minor,
    )
    return db.scalars(stmt).first() is not None


def _cashback_exists(db: DbSession, programme_id: UUID, row: LegacyCashbackRow) -> bool:
    """Return whether this programme row is already stored.

    Returns:
        True when the day, merchant, and cashback amount match.
    """
    stmt = select(CashbackEntry.id).where(
        CashbackEntry.program_id == programme_id,
        CashbackEntry.entry_date == row.booking_date,
        CashbackEntry.merchant == row.description,
        CashbackEntry.cashback_minor == row.cashback_minor,
    )
    return db.scalars(stmt).first() is not None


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


def _overlap(row: LegacySpendRow, source: str) -> LegacyOverlap:
    """Build one staged spend row.

    Returns:
        The row.
    """
    label = row.category if row.category is not None else _WITHDRAWAL
    return LegacyOverlap(
        value_date=row.booking_date,
        description_norm=description_norm(row.description),
        amount_minor=row.amount_minor,
        legacy_category=label,
        legacy_label=None,
        scope_label="Conjunta",
        row_no=row.row_no,
        source=source,
    )
