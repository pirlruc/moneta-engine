"""Cash, card, cashback, and adjustment rows from a legacy workbook."""

from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from legacy_support import line
from moneta.auth.passwords import hash_password
from moneta.cli import main
from moneta.migration.apply import apply_book
from moneta.migration.dry_run import dry_run
from moneta.models import (
    Account,
    AppUser,
    CashbackEntry,
    CashbackProgram,
    LegacyOverlap,
    ReferenceIncome,
    SettlementAdjustment,
    Txn,
    TxnLink,
)
from moneta_contracts.legacy import LegacyAdjustment
from moneta_ingest.legacy_workbook import read
from moneta_ingest.synthetic_legacy import (
    bank_sheet,
    card_row,
    card_sheet,
    cash_row,
    cash_sheet,
    cashback_sheet,
    render,
    scope_sheet,
)

pytest_plugins = ("legacy_support",)

_CLOCK = datetime(2024, 6, 1, tzinfo=UTC)
_USER = "legacyapply"


def _user(db: Session) -> AppUser:
    """Insert the confirming user.

    Returns:
        The user.
    """
    row = AppUser(
        username=_USER,
        display_name="A",
        password_hash=hash_password("fixture-pass-1"),
        locale="en",
    )
    db.add(row)
    db.flush()
    return row


def _book() -> bytes:
    """Return a workbook with cash, card, and cashback rows.

    Returns:
        The xlsx bytes.
    """
    bank = (line(None, category="Despesas Cartão Crédito"),)
    cash = (
        cash_row("Cetelem - COMPRA LOJA TESTE"),
        cash_row("COMPRA LOJA CASA", 2),
        cash_row("Plutus - COMPRA LOJA TESTE", 3),
    )
    cards = (
        card_row(1.5, settled="03-01-2024"),
        card_row(1, settled="03-01-2024", description="COMPRA LOJA CASA"),
        card_row(1, settled="08-01-2024"),
        card_row(1, settled=None),
        card_row(1, settled="03-01-2024", category=None),
    )
    cetelem = (
        ("05-01-2024", "COMPRA LOJA TESTE", -10, 0.30),
        ("05-01-2024", "COMPRA LOJA TESTE", -1, 0.05),
        ("05-01-2024", "COMPRA LOJA TESTE", -1, 0.05),
    )
    curve = (("05-01-2024", "COMPRA LOJA CASA", 0.1, "X"),)
    plutus = (("05-01-2024", "COMPRA LOJA CASA", -2, 0.02, 0.05, 5),)
    ajuda = (
        ("Conjunta", "01-06-2024"),
        ("Isolada - Fixturea", None),
        ("Isolada - Fixtureb", None),
    )
    return render((
        bank_sheet(bank),
        cash_sheet(cash),
        card_sheet(cards),
        cashback_sheet(cetelem, curve, plutus),
        scope_sheet(ajuda),
    ))


def _adjusted(db: Session, user: AppUser, book: bytes, *, apply: bool = True) -> None:
    """Apply a workbook to which one dated and one undated adjustment are added.

    No sheet gives a dated adjustment yet, so the rows are built here.
    """
    rows = [
        LegacyAdjustment(
            row_no=1, label="Ajuste teste", amount_minor=500, booking_date=date(2024, 1, 9)
        ),
        LegacyAdjustment(row_no=2, label="Rendimento teste", amount_minor=200),
    ]
    found = read(book).model_copy(update={"adjustments": rows})
    dry_run(db, found, {}, None)
    if apply:
        apply_book(db, found, None, user.id, _CLOCK)


def _amount(db: Session, name: str, user: AppUser) -> int:
    """Return the amount stored on one named account for this user.

    Returns:
        The minor-unit amount.
    """
    stmt = (
        select(Txn.amount_minor)
        .join(Account, Account.id == Txn.account_id)
        .where(Account.name == name, Txn.confirmed_by == user.id)
    )
    return db.scalars(stmt).one()


def test_withdrawals_pick_an_account_and_flip_a_positive_amount(
    session: Session,
    tmp_path: Path,
) -> None:
    """Cetelem and Plutus keep their accounts. A positive amount is stored negative."""
    user = _user(session)
    path = tmp_path / "book.xlsx"
    path.write_bytes(_book())
    code = main(("migrate-legacy", str(path), "--apply", "--user", _USER), session, _CLOCK)
    cetelem = _amount(session, "Cetelem", user)
    plutus = session.scalars(select(Account).where(Account.name == "Plutus")).one()
    assert code == 0
    assert cetelem == -1000
    assert plutus.closed_on == date(2000, 1, 1)


def test_one_card_links_and_the_others_stay_unlinked(session: Session, tmp_path: Path) -> None:
    """The first card uses the free bank settlement. The other cards do not."""
    _user(session)
    path = tmp_path / "book.xlsx"
    path.write_bytes(_book())
    main(("migrate-legacy", str(path), "--apply", "--user", _USER), session, _CLOCK)
    barclays = select(Account.id).where(Account.name == "Barclays")
    owned = select(Txn.id).where(Txn.account_id.in_(barclays))
    links = session.scalar(
        select(func.count()).select_from(TxnLink).where(TxnLink.to_txn_id.in_(owned))
    )
    assert links == 1


def test_cashback_links_only_the_matching_cetelem_line(session: Session, tmp_path: Path) -> None:
    """The live programme links one row. Another programme stays inactive."""
    _user(session)
    path = tmp_path / "book.xlsx"
    path.write_bytes(_book())
    main(("migrate-legacy", str(path), "--apply", "--user", _USER), session, _CLOCK)
    main(("migrate-legacy", str(path), "--apply", "--user", _USER), session, _CLOCK)
    live = session.scalars(select(CashbackProgram).where(CashbackProgram.code == "cetelem")).one()
    other = session.scalars(select(CashbackProgram).where(CashbackProgram.code == "curve")).one()
    linked = session.scalar(
        select(func.count())
        .select_from(CashbackEntry)
        .where(CashbackEntry.program_id == live.id, CashbackEntry.txn_id.is_not(None))
    )
    assert live.active is True
    assert other.active is False
    assert linked == 1
    stored = session.scalar(
        select(func.count()).select_from(CashbackEntry).where(CashbackEntry.program_id == live.id)
    )
    assert stored == 3


def test_two_adults_store_a_settlement_and_a_reference(session: Session) -> None:
    """A dated label is a settlement. An undated label uses the sheet start."""
    user = _user(session)
    _adjusted(session, user, _book())
    _adjusted(session, user, _book())
    settlement = session.scalars(
        select(SettlementAdjustment).where(SettlementAdjustment.label == "Ajuste teste")
    ).one()
    income = session.scalars(
        select(ReferenceIncome).where(ReferenceIncome.label == "Rendimento teste")
    ).one()
    assert settlement.amount_minor == 500
    assert income.monthly_minor == 200
    assert income.months_per_year == 14
    assert income.valid_from == date(2024, 6, 1)


def test_one_adult_skips_the_settlement_and_uses_the_epoch(session: Session) -> None:
    """Without two personal members a dated label is skipped and income starts at the epoch."""
    user = _user(session)
    _adjusted(session, user, render((cash_sheet((cash_row(),)),)))
    stored = session.scalar(
        select(func.count())
        .select_from(SettlementAdjustment)
        .where(SettlementAdjustment.label == "Ajuste teste")
    )
    income = session.scalars(
        select(ReferenceIncome).where(ReferenceIncome.label == "Rendimento teste")
    ).one()
    assert stored == 0
    assert income.valid_from == date(2000, 1, 1)


def test_a_later_withdrawal_is_staged(session: Session, tmp_path: Path) -> None:
    """A withdrawal after the cutoff is staged and a second apply does not repeat it."""
    user = _user(session)
    path = tmp_path / "book.xlsx"
    rows = tuple(cash_row(amount=1, booking=day) for day in ("03-01-2024", "05-01-2024"))
    path.write_bytes(render((cash_sheet(rows),)))
    argv = ("migrate-legacy", str(path), "--cutoff", "2024-01-03", "--apply", "--user", _USER)
    main(argv, session, _CLOCK)
    main(argv, session, _CLOCK)
    stored = session.scalar(
        select(func.count()).select_from(Txn).where(Txn.confirmed_by == user.id)
    )
    staged = session.scalar(
        select(func.count())
        .select_from(LegacyOverlap)
        .where(LegacyOverlap.source == "levantamento")
    )
    assert stored == 1
    assert staged == 1
