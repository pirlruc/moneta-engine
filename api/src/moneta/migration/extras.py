"""Register legacy cash and closed-card rows."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.migration.counts import ApplyCounts
from moneta.migration.lookup import Batch, Lookup, settlements
from moneta.migration.rewards import apply_rewards
from moneta.migration.routes import CARD, routed
from moneta.models import Account, Allocation, LegacyOverlap, Txn, TxnLink
from moneta_contracts.legacy import LegacySpendRow, LegacyWorkbook
from moneta_contracts.statements import ParsedLine
from moneta_ingest.fingerprint import occurrences, row_fingerprint
from moneta_ingest.normalize import classify_type, description_norm, merchant_key

_EPOCH = date(2000, 1, 1)
_WITHDRAWAL = "Despesas Levantamento"


@dataclass(frozen=True)
class Actor:
    """Who confirms the lines, when, and the last day that is registered."""

    user_id: UUID
    now: datetime
    cutoff: date | None


@dataclass(frozen=True)
class _Spend:
    """One spend row, with its account and the description it is stored with."""

    source: str
    account_id: UUID
    description: str
    category: str
    row: LegacySpendRow


@dataclass
class _Tally:
    """Running counts for the spend tables."""

    registered: int = 0
    overlap: int = 0
    skipped: int = 0
    unlinked: int = 0


@dataclass(frozen=True)
class _Run:
    """What every spend line of one run shares."""

    actor: Actor
    found: Lookup
    batch: Batch
    tally: _Tally


def apply_rest(
    db: DbSession,
    book: LegacyWorkbook,
    actor: Actor,
    found: Lookup,
) -> ApplyCounts:
    """Register the cash, card, cashback, and reference rows.

    A cash or card row after the cutoff is staged. A card line links to the
    bank settlement on its settlement date when that line is still free.

    Returns:
        The counts for these tables. Bank lines are not included.
    """
    run = _Run(actor, found, Batch(), _Tally())
    cash = _cash(db, book.levantamento)
    cards = _cards(db, book.cartao, run.tally)
    _register(run, cash)
    linkable = _register(run, cards)
    run.batch.save(db)
    _link(db, linkable, run)
    run.batch.save(db)
    rewards = apply_rewards(db, book)
    return ApplyCounts(
        run.tally.registered + rewards.registered,
        run.tally.overlap,
        run.tally.skipped + rewards.skipped,
        run.tally.unlinked,
    )


def account(db: DbSession, name: str, kind: str, *, closed: bool) -> Account:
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


def _cash(db: DbSession, rows: Sequence[LegacySpendRow]) -> tuple[_Spend, ...]:
    """Send each withdrawal row to the account its description names.

    Returns:
        The rows with their accounts.
    """
    ids: dict[str, UUID] = {}
    spent: list[_Spend] = []
    for row in rows:
        name, description = routed(row.description)
        if name not in ids:
            kind = "credit_card" if name in CARD else "cash"
            ids[name] = account(db, name, kind, closed=name == "Plutus").id
        category = row.category or _WITHDRAWAL
        spent.append(_Spend("levantamento", ids[name], description, category, row))
    return tuple(spent)


def _cards(db: DbSession, rows: Sequence[LegacySpendRow], tally: _Tally) -> tuple[_Spend, ...]:
    """Put each card row on the closed card. A row without a category is skipped.

    Returns:
        The rows with their account.
    """
    if not rows:
        return ()
    card = account(db, "Barclays", "credit_card", closed=True).id
    tally.skipped += sum(1 for row in rows if row.category is None)
    return tuple(
        _Spend("cartao", card, row.description, row.category, row)
        for row in rows
        if row.category is not None
    )


def _register(run: _Run, spent: Sequence[_Spend]) -> tuple[tuple[Txn, LegacySpendRow], ...]:
    """Stage rows after the cutoff and add the others that are not stored.

    Returns:
        The new lines, in order.
    """
    due = tuple(item for item in spent if not _later(run, item))
    prints = tuple(_digest(item) for item in due)
    saved: list[tuple[Txn, LegacySpendRow]] = []
    for item, digest, rank in zip(due, prints, occurrences(prints), strict=True):
        if (item.account_id, digest, rank) in run.found.stored:
            run.tally.skipped += 1
            continue
        txn = _txn(run, item, digest, rank)
        run.batch.lines.append(txn)
        _part(run, txn.id, item)
        run.tally.registered += 1
        saved.append((txn, item.row))
    return tuple(saved)


def _later(run: _Run, item: _Spend) -> bool:
    """Stage a row dated after the cutoff.

    Returns:
        Whether the row is after the cutoff.
    """
    cutoff = run.actor.cutoff
    if cutoff is None or item.row.booking_date <= cutoff:
        return False
    if (item.source, item.row.row_no, -item.row.amount_minor) in run.found.staged:
        run.tally.skipped += 1
        return True
    run.batch.staged.append(
        LegacyOverlap(
            value_date=item.row.booking_date,
            description_norm=description_norm(item.description),
            amount_minor=-item.row.amount_minor,
            legacy_category=item.category,
            legacy_label=item.row.detail,
            scope_label=item.row.scope,
            row_no=item.row.row_no,
            source=item.source,
        )
    )
    run.tally.overlap += 1
    return True


def _txn(run: _Run, item: _Spend, digest: bytes, rank: int) -> Txn:
    """Build the ledger line. Spending is positive in the sheet and a debit here.

    Returns:
        The unsaved line.
    """
    amount = -item.row.amount_minor
    norm = description_norm(item.description)
    kind = classify_type(norm, amount)
    key, _reference = merchant_key(norm, kind, amount)
    return Txn(
        id=uuid4(),
        account_id=item.account_id,
        booking_date=item.row.booking_date,
        value_date=item.row.booking_date,
        description_raw=item.description,
        description_norm=norm,
        merchant_key=key,
        txn_type=kind.value,
        amount_minor=amount,
        currency="EUR",
        fingerprint=digest,
        occurrence=rank,
        confirmed_by=run.actor.user_id,
        confirmed_at=run.actor.now,
        legacy=True,
    )


def _part(run: _Run, txn_id: UUID, item: _Spend) -> None:
    """Add the single part of a spend line, with its scope and mapped label."""
    subcategory_id: UUID | None = None
    tags: tuple[UUID, ...] = ()
    if item.row.detail is not None:
        subcategory_id, tags = run.found.maps[item.category, item.row.detail]
    part = Allocation(
        txn_id=txn_id,
        position=0,
        amount_minor=-item.row.amount_minor,
        scope_id=run.found.scope(item.row.scope),
        category_id=run.found.categories[item.category],
        subcategory_id=subcategory_id,
        source="legacy",
    )
    run.batch.part(part, tags if subcategory_id is not None else ())


def _link(db: DbSession, saved: Sequence[tuple[Txn, LegacySpendRow]], run: _Run) -> None:
    """Link each new card line to a free bank settlement, or count the miss."""
    if not saved:
        return
    free = settlements(db)
    for txn, row in saved:
        ids = free.get(row.settlement_date) if row.settlement_date else None
        if not ids:
            run.tally.unlinked += 1
            continue
        run.batch.links.append(
            TxnLink(
                from_txn_id=ids.pop(0),
                to_txn_id=txn.id,
                link_type="card_settlement",
                created_by="auto",
            )
        )


def _digest(item: _Spend) -> bytes:
    """Hash one spend line. The balance is empty.

    Returns:
        The digest.
    """
    line = ParsedLine(
        row_no=item.row.row_no,
        booking_date=item.row.booking_date,
        value_date=item.row.booking_date,
        description=item.description,
        amount_minor=-item.row.amount_minor,
        currency="EUR",
    )
    return row_fingerprint(str(item.account_id), line, description_norm(item.description))
