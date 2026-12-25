"""A workbook of the household's size is registered with a fixed number of statements."""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from sqlalchemy import event, func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from legacy_support import CHILDREN
from moneta.auth.passwords import hash_password
from moneta.cli import main
from moneta.models import Allocation, AppUser, Category, Txn
from moneta_ingest.synthetic_legacy import (
    bank_row,
    bank_sheet,
    card_row,
    card_sheet,
    cash_row,
    cash_sheet,
    cashback_sheet,
    render,
)

pytest_plugins = ("legacy_support",)

_CLOCK = datetime(2024, 6, 1, tzinfo=UTC)
_BANK = 7580
# The bound does not grow with the rows. Inserts go out in pages of 1,000.
_STATEMENTS = 250


def _day(index: int) -> str:
    """Return a text day.

    Returns:
        `DD-MM-YYYY`.
    """
    return (date(2015, 1, 1) + timedelta(days=index % 3000)).strftime("%d-%m-%Y")


def _book() -> bytes:
    """Return a workbook with as many rows as the real one.

    Returns:
        The xlsx bytes.
    """
    bank = tuple(
        bank_row(
            _day(index),
            -1,
            detail="Loja",
            category=CHILDREN[0] if index % 9 == 0 else "Despesas Casa",
        )
        for index in range(_BANK)
    )
    cash = tuple(cash_row(amount=1, booking=_day(index)) for index in range(2190))
    cards = tuple(card_row(1, settled=None) for _index in range(160))
    rewards = tuple((_day(index), "COMPRA LOJA TESTE", 1, 0.03) for index in range(527))
    other = tuple((_day(index), "COMPRA LOJA CASA", 1, 0.03) for index in range(140))
    paid = tuple((_day(index), "COMPRA LOJA CASA", 1, 1, 0.03) for index in range(479))
    return render((
        bank_sheet(bank),
        cash_sheet(cash),
        card_sheet(cards),
        cashback_sheet(rewards, other, paid),
    ))


@contextmanager
def _counted(db: Session) -> Iterator[list[str]]:
    """Count the statements sent on this connection.

    Yields:
        A list with one entry per statement.
    """
    sent: list[str] = []

    def seen(_conn: object, _cursor: object, statement: str, *_args: object) -> None:
        sent.append(statement.split("(")[0][:40])

    bind = db.get_bind()
    engine = bind if isinstance(bind, Engine) else bind.engine
    event.listen(engine, "before_cursor_execute", seen)
    try:
        yield sent
    finally:
        event.remove(engine, "before_cursor_execute", seen)


def test_a_full_workbook_is_registered_in_batches(session: Session, tmp_path: Path) -> None:
    """Every row becomes a line, and a second run adds none."""
    _user(session)
    path = tmp_path / "large.xlsx"
    path.write_bytes(_book())
    first = _apply(session, path)
    stored = _registered(session)
    assert stored > 7000
    second = _apply(session, path)
    assert _registered(session) == stored
    assert max(first, second) < _STATEMENTS
    child = session.scalars(select(Category).where(Category.legacy_name == CHILDREN[0])).one()
    assert child.code == "child_1"
    assert session.scalar(
        select(func.count()).select_from(Allocation).where(Allocation.category_id == child.id)
    )


def _user(db: Session) -> None:
    """Insert the confirming user."""
    db.add(
        AppUser(
            username="legacyapply",
            display_name="A",
            password_hash=hash_password("fixture-pass-1"),
            locale="en",
        )
    )
    db.flush()


def _apply(db: Session, path: Path) -> int:
    """Apply the workbook in under a minute.

    Returns:
        How many statements were sent.
    """
    argv = ("migrate-legacy", str(path), "--child", CHILDREN[0], "--apply", "--user", "legacyapply")
    started = time.monotonic()
    with _counted(db) as sent:
        assert main(argv, db, _CLOCK) == 0
    assert time.monotonic() - started < 60
    return len(sent)


def _registered(db: Session) -> int:
    """Count the lines the user confirmed.

    Returns:
        The count.
    """
    owned = select(func.count()).select_from(Txn).join(AppUser, AppUser.id == Txn.confirmed_by)
    return db.scalar(owned) or 0
