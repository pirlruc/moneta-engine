"""Cash, card, cashback, and adjustment rows from a legacy workbook."""

from datetime import UTC, date, datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from legacy_support import line
from moneta.auth.passwords import hash_password
from moneta.cli import main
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
from moneta_ingest.legacy_workbook import (
    adjustment_titles,
    ajuda_titles,
    cartao_titles,
    cashback_titles,
    conta_titles,
    levantamento_titles,
)
from moneta_ingest.synthetic_legacy import render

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
    """Return a workbook with cash, card, cashback, and adjustment rows.

    Returns:
        The xlsx bytes.
    """
    bank = (line(None, category="Despesas Cartão Crédito"),)
    cash = (
        ("05-01-2024", "COMPRA LOJA TESTE", 10, "Cetelem - 01"),
        ("05-01-2024", "COMPRA LOJA CASA", -2, "Despesas Casa"),
        ("05-01-2024", "COMPRA LOJA TESTE", 3, "Plutus - 01"),
    )
    cards = (
        ("06-01-2024", "COMPRA LOJA TESTE", -1.5, "Despesas Casa", "03-01-2024"),
        ("06-01-2024", "COMPRA LOJA CASA", -1, "Despesas Casa", "03-01-2024"),
        ("08-01-2024", "COMPRA LOJA TESTE", -1, "Despesas Casa", "08-01-2024"),
        ("06-01-2024", "COMPRA LOJA TESTE", -1, "Despesas Casa", None),
        ("06-01-2024", "COMPRA LOJA TESTE", -1, None, "03-01-2024"),
    )
    rewards = (
        ("05-01-2024", "COMPRA LOJA TESTE", -10, 0.30, "Cetelem"),
        ("05-01-2024", "COMPRA LOJA CASA", -2, 0.10, "Outro"),
        ("05-01-2024", "COMPRA LOJA TESTE", -1, 0.05, "Cetelem"),
    )
    adjustments = (
        ("Ajuste teste", 5, "09-01-2024"),
        ("Rendimento teste", 2, None),
    )
    ajuda = (
        ("Conjunta", "01-06-2024"),
        ("Isolada - Fixturea", None),
        ("Isolada - Fixtureb", None),
    )
    return render((
        ("Conta", conta_titles(), bank),
        ("Levantamento", levantamento_titles(), cash),
        ("Cartao", cartao_titles(), cards),
        ("Cashback", cashback_titles(), rewards),
        ("Ajuste", adjustment_titles(), adjustments),
        ("Ajuda", ajuda_titles(), ajuda),
    ))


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
    other = session.scalars(select(CashbackProgram).where(CashbackProgram.code == "outro")).one()
    linked = session.scalar(
        select(func.count())
        .select_from(CashbackEntry)
        .where(CashbackEntry.program_id == live.id, CashbackEntry.txn_id.is_not(None))
    )
    assert live.active is True
    assert other.active is False
    assert linked == 1


def test_two_adults_store_a_settlement_and_a_reference(session: Session, tmp_path: Path) -> None:
    """A dated label is a settlement. An undated label uses the sheet start."""
    _user(session)
    path = tmp_path / "book.xlsx"
    path.write_bytes(_book())
    main(("migrate-legacy", str(path), "--apply", "--user", _USER), session, _CLOCK)
    main(("migrate-legacy", str(path), "--apply", "--user", _USER), session, _CLOCK)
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


def test_one_adult_skips_the_settlement_and_uses_the_epoch(
    session: Session,
    tmp_path: Path,
) -> None:
    """Without two personal members a dated label is skipped and income starts at the epoch."""
    _user(session)
    path = tmp_path / "book.xlsx"
    path.write_bytes(
        render((
            (
                "Ajuste",
                adjustment_titles(),
                (
                    ("Ajuste teste", 4, "09-01-2024"),
                    ("Rendimento teste", 2, None),
                ),
            ),
        ))
    )
    code = main(("migrate-legacy", str(path), "--apply", "--user", _USER), session, _CLOCK)
    stored = session.scalar(
        select(func.count())
        .select_from(SettlementAdjustment)
        .where(SettlementAdjustment.label == "Ajuste teste")
    )
    income = session.scalars(
        select(ReferenceIncome).where(ReferenceIncome.label == "Rendimento teste")
    ).one()
    assert code == 0
    assert stored == 0
    assert income.valid_from == date(2000, 1, 1)


def test_a_later_withdrawal_is_staged(session: Session, tmp_path: Path) -> None:
    """A withdrawal after the cutoff is staged and a second apply does not repeat it."""
    user = _user(session)
    path = tmp_path / "book.xlsx"
    path.write_bytes(
        render((
            (
                "Levantamento",
                levantamento_titles(),
                (
                    ("03-01-2024", "COMPRA LOJA TESTE", 1, "Despesas Casa"),
                    ("05-01-2024", "COMPRA LOJA TESTE", 1, "Despesas Casa"),
                ),
            ),
        ))
    )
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
