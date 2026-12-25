"""Applying a legacy workbook registers bank lines and stages the rest."""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from legacy_support import conta_book, ledger_ids, line, mapping
from moneta.auth.passwords import hash_password
from moneta.cli import main
from moneta.migration.apply import apply_book, claim
from moneta.migration.dry_run import dry_run
from moneta.models import (
    Account,
    Allocation,
    AllocationTag,
    AppUser,
    Job,
    LegacyOverlap,
    Tag,
    Txn,
)
from moneta_ingest.legacy_workbook import read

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


@dataclass(frozen=True)
class _Row:
    """One synthetic bank row."""

    detail: str | None
    amount: float = -1.5
    booking: str = "02-01-2024"
    value: str = "03-01-2024"
    text: str = "COMPRA LOJA TESTE"
    scope: str = "Conjunta"

    def cells(self) -> tuple[object, ...]:
        """Return the sheet cells.

        Returns:
            The cells.
        """
        return (
            self.booking,
            self.value,
            self.text,
            self.amount,
            self.scope,
            "Despesas Casa",
            self.detail,
        )


def test_apply_registers_one_grouped_line(session: Session, tmp_path: Path) -> None:
    """Two joint rows and one personal row become one confirmed legacy line."""
    user = _user(session)
    path = tmp_path / "book.xlsx"
    rows = (_Row("Loja").cells(), _Row("Loja").cells(), _Row(None, scope="Isolada - A").cells())
    path.write_bytes(conta_book(rows))
    code = main(("migrate-legacy", str(path), "--apply", "--user", _USER), session, _CLOCK)
    txn = session.scalars(select(Txn).where(Txn.confirmed_by == user.id)).one()
    parts = list(session.scalars(select(Allocation).where(Allocation.txn_id == txn.id)))
    assert code == 0
    assert txn.legacy is True
    assert txn.amount_minor == -450
    assert txn.confirmed_by == user.id
    assert len(parts) == 3
    assert {part.source for part in parts} == {"legacy"}


def test_apply_copies_the_mapped_tag(session: Session, tmp_path: Path) -> None:
    """A rare detail keeps the tag the dry run stored."""
    _user(session)
    path = tmp_path / "book.xlsx"
    path.write_bytes(conta_book((_Row("Loja").cells(),)))
    main(("migrate-legacy", str(path), "--apply", "--user", _USER), session, _CLOCK)
    tag = session.scalars(select(Tag).where(Tag.name == "Loja")).one()
    link = session.scalars(select(AllocationTag).where(AllocationTag.tag_id == tag.id)).first()
    assert link is not None


def test_apply_queues_one_retrain(session: Session, tmp_path: Path) -> None:
    """Registering a line queues one retrain and does not register the file twice."""
    user = _user(session)
    path = tmp_path / "book.xlsx"
    rows = (_Row("Loja", value="03-01-2024").cells(), _Row("Loja", value="04-01-2024").cells())
    path.write_bytes(conta_book(rows))
    argv = ("migrate-legacy", str(path), "--cutoff", "2024-01-03", "--apply", "--user", _USER)
    first = main(argv, session, _CLOCK)
    second = main(argv, session, _CLOCK)
    stored = session.scalar(
        select(func.count()).select_from(Txn).where(Txn.confirmed_by == user.id)
    )
    staged = session.scalar(
        select(func.count())
        .select_from(LegacyOverlap)
        .where(LegacyOverlap.description_norm == "COMPRA LOJA TESTE")
    )
    job = session.scalars(select(Job).where(Job.payload == {"source": "legacy"})).one()
    assert first == 0
    assert second == 0
    assert stored == 1
    assert staged == 1
    assert job.kind == "retrain_model"


def test_a_fee_stays_separate_from_its_neighbours(session: Session, tmp_path: Path) -> None:
    """Fees, a sign change, and a different date or text do not share a line."""
    user = _user(session)
    rows = (
        _Row("Loja").cells(),
        _Row("Loja").cells(),
        _Row("Loja", amount=1.5).cells(),
        _Row("Loja", amount=1.5, value="05-01-2024").cells(),
        _Row("Loja", value="05-01-2024", text="COMPRA LOJA CASA").cells(),
        _Row("Loja", booking="01-01-2024").cells(),
        _Row("Loja", text="TAXA TESTE").cells(),
        _Row("Loja", text="TAXA TESTE").cells(),
    )
    path = tmp_path / "book.xlsx"
    path.write_bytes(conta_book(rows))
    code = main(("migrate-legacy", str(path), "--apply", "--user", _USER), session, _CLOCK)
    amounts = list(session.scalars(select(Txn.amount_minor).where(Txn.confirmed_by == user.id)))
    assert code == 0
    assert sorted(amounts) == [-300, -150, -150, -150, -150, 150, 150]


def test_a_cleared_mapping_registers_without_a_subcategory(session: Session) -> None:
    """A mapping the person cleared does not put a subcategory on the line."""
    book = read(conta_book((_Row("Loja").cells(),)))
    dry_run(session, book, {}, None)
    mapping(session, "Loja").subcategory_id = None
    user = _user(session)
    apply_book(session, book, None, user.id, _CLOCK)
    session.commit()
    part = session.scalars(select(Allocation).join(Txn).where(Txn.confirmed_by == user.id)).one()
    assert part.subcategory_id is None


def test_claim_marks_the_subset_that_sums(session: Session, tmp_path: Path) -> None:
    """Two staged rows that sum to the line are claimed by it and the other stays free."""
    user = _user(session)
    rows = (
        _Row("Loja", value="04-01-2024").cells(),
        _Row("Loja", value="04-01-2024").cells(),
        _Row("Loja", amount=-0.5, value="04-01-2024").cells(),
    )
    path = tmp_path / "book.xlsx"
    path.write_bytes(conta_book(rows))
    argv = ("migrate-legacy", str(path), "--cutoff", "2024-01-03", "--apply", "--user", _USER)
    main(argv, session, _CLOCK)
    paid = _registered(session, user)
    matched = claim(session, date(2024, 1, 4), "COMPRA LOJA TESTE", -300, paid)
    missed = claim(session, date(2024, 1, 4), "COMPRA LOJA TESTE", -1, paid)
    left = session.scalar(
        select(func.count())
        .select_from(LegacyOverlap)
        .where(
            LegacyOverlap.description_norm == "COMPRA LOJA TESTE",
            LegacyOverlap.claimed_txn_id.is_(None),
        )
    )
    assert matched is not None
    assert len(matched) == 2
    assert missed is None
    assert left == 1


def _registered(db: Session, user: AppUser) -> UUID:
    """Register one line that can hold a claim.

    Returns:
        Its id.
    """
    account = Account(name="Conta", kind="checking", institution="Banco", currency="EUR")
    db.add(account)
    db.flush()
    paid = Txn(
        account_id=account.id,
        booking_date=date(2024, 1, 4),
        value_date=date(2024, 1, 4),
        description_raw="COMPRA LOJA TESTE",
        description_norm="COMPRA LOJA TESTE",
        merchant_key="LOJA TESTE",
        txn_type="purchase",
        amount_minor=-300,
        currency="EUR",
        fingerprint=b"\x03" * 32,
        occurrence=0,
        confirmed_by=user.id,
        confirmed_at=_CLOCK,
    )
    db.add(paid)
    db.flush()
    return paid.id


def test_apply_without_a_user_writes_nothing(
    session: Session,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`--apply` without a user does not open a path that exists."""
    path = tmp_path / "book.xlsx"
    path.write_bytes(conta_book((line(None),)))
    before = ledger_ids(session)
    code = main(("migrate-legacy", str(path), "--apply"), session, _CLOCK)
    assert code == 2
    assert ledger_ids(session) == before
    assert capsys.readouterr().out == ""


def test_an_unknown_user_is_refused_before_reading(
    session: Session,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An unknown user returns 4 and does not need the file to exist."""
    code = main(("migrate-legacy", "missing.xlsx", "--apply", "--user", "ghost"), session, _CLOCK)
    assert code == 4
    assert capsys.readouterr().err == "unknown_user ghost\n"
