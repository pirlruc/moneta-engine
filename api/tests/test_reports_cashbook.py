"""Cash, cashback, and card reconciliation. Nothing is registered by the report."""

from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSession

from auth_support import database
from moneta.models import AppUser, CashbackEntry, CashbackProgram, Statement, Txn
from report_support import buy, kept, number, read

_CASH = "/api/v1/reports/cash?from=2099-06-01&to=2099-06-30"
_DASH = "/api/v1/reports/dashboard?month=2099-04"


def test_itemized_cash_reduces_what_is_unexplained(account: tuple[TestClient, str]) -> None:
    """A cash expense is recorded and no longer unexplained."""
    with kept(account) as (client, _username, _checking, cash):
        before = _june(client)
        buy(client, cash, "varias", -3000, "2099-06-03")
        after = _june(client)
        assert after[0] - before[0] == 0
        assert after[1] - before[1] == 3000
        assert after[2] - before[2] == -3000


def test_a_withdrawal_stays_unexplained(account: tuple[TestClient, str]) -> None:
    """A bank withdrawal increases the unexplained figure."""
    with kept(account) as (client, username, checking, _cash):
        before = _june(client)
        _txn(checking, username, -1500, datetime(2099, 6, 2, tzinfo=UTC).date(), "withdrawal")
        after = _june(client)
        assert after[0] - before[0] == 1500
        assert after[2] - before[2] == 1500


def test_cetelem_cashback_is_the_month_total(account: tuple[TestClient, str]) -> None:
    """The dashboard adds Cetelem cashback and leaves other programmes out."""
    with kept(account) as (client, _username, _checking, _cash):
        before = number(read(client, _DASH), "cashback_minor")
        entry = _entry(_program("cetelem", None, active=True))
        try:
            assert number(read(client, _DASH), "cashback_minor") - before == 40
        finally:
            _delete_entry(entry)


def test_a_statement_estimates_cashback_and_reconciles(
    account: tuple[TestClient, str],
) -> None:
    """Reported cashback is compared with the rate, and each statement has a status."""
    with kept(account) as (client, username, checking, _cash):
        code = f"r{uuid4().hex[:8]}"
        inactive_code = f"a{uuid4().hex[:8]}"
        program = _program(code, checking, active=True, rate=300)
        inactive = _program(inactive_code, None, active=False)
        statements = _statements(checking, username)
        try:
            _expect(client, code, inactive_code, statements)
        finally:
            _wipe(program, inactive, statements)


def _expect(
    client: TestClient,
    code: str,
    inactive: str,
    statements: tuple[str, str, str],
) -> None:
    """The inactive programme is hidden, and the three statuses are distinct."""
    hidden = client.get(f"/api/v1/reports/cashback?program={inactive}&year=2099")
    shown = client.get(
        f"/api/v1/reports/cashback?program={inactive}&year=2099&include_inactive=true"
    )
    report = read(client, f"/api/v1/reports/cashback?program={code}&year=2099")
    cards = read(client, "/api/v1/reports/card-reconciliation")
    assert hidden.status_code == 404
    assert shown.status_code == 200
    assert _statement_row(report, statements[0])["difference_minor"] == -50
    assert number(report, "cumulative_minor") == 500
    assert _status(cards, statements[0]) == "missing_statement"
    assert _status(cards, statements[1]) == "reconciled"
    assert _status(cards, statements[2]) == "amount_mismatch"


def _june(client: TestClient) -> tuple[int, int, int]:
    """Withdrawals, recorded cash, and the unexplained remainder.

    Returns:
        The three minor totals for June 2099.
    """
    document = read(client, _CASH)
    rows = document.get("months")
    assert isinstance(rows, list)
    for row in rows:
        if isinstance(row, dict) and row.get("period") == "2099-06":
            return _triple(row)
    return 0, 0, 0


def _triple(row: dict[str, object]) -> tuple[int, int, int]:
    """Three integers from one month.

    Returns:
        Withdrawals, recorded, unexplained.
    """
    withdrawn = row.get("withdrawals_minor")
    recorded = row.get("recorded_minor")
    left = row.get("unexplained_minor")
    assert isinstance(withdrawn, int)
    assert isinstance(recorded, int)
    assert isinstance(left, int)
    return withdrawn, recorded, left


def _program(code: str, account: str | None, *, active: bool, rate: int | None = 300) -> str:
    """Create a programme.

    Returns:
        The id.
    """
    with database() as db:
        found = db.scalars(select(CashbackProgram.id).where(CashbackProgram.code == code)).first()
        if found is not None:
            return str(found)
        row = CashbackProgram(
            code=code,
            name=code,
            active=active,
            default_rate_bp=rate,
            account_id=None if account is None else UUID(account),
        )
        db.add(row)
        db.flush()
        return str(row.id)


def _entry(program: str) -> str:
    """Add one Cetelem amount in April 2099.

    Returns:
        The entry id.
    """
    with database() as db:
        row = CashbackEntry(
            program_id=UUID(program),
            entry_date=datetime(2099, 4, 8, tzinfo=UTC).date(),
            merchant="TAXA TESTE",
            base_minor=-1000,
            cashback_minor=40,
            source="legacy",
        )
        db.add(row)
        db.flush()
        return str(row.id)


def _statements(account: str, username: str) -> tuple[str, str, str]:
    """Three statements: unmatched, equal, and short.

    Returns:
        Their ids.
    """
    equal = _txn(account, username, -10000)
    short = _txn(account, username, -9000)
    with database() as db:
        missing = _statement(db, account, None, 250)
        matched = _statement(db, account, equal, 250)
        mismatch = _statement(db, account, short, None)
        db.flush()
        return str(missing.id), str(matched.id), str(mismatch.id)


def _statement(
    db: DbSession,
    account: str,
    settlement: str | None,
    reported: int | None,
) -> Statement:
    """One February 2099 statement.

    Returns:
        The row.
    """
    row = Statement(
        account_id=UUID(account),
        period_start=datetime(2099, 2, 1, tzinfo=UTC).date(),
        period_end=datetime(2099, 2, 28, tzinfo=UTC).date(),
        statement_date=datetime(2099, 2, 28, tzinfo=UTC).date(),
        previous_balance_minor=0,
        purchases_minor=-10000,
        payments_minor=0,
        new_balance_minor=-10000,
        amount_debited_minor=10000,
        cashback_reported_minor=reported,
        settlement_txn_id=None if settlement is None else UUID(settlement),
    )
    db.add(row)
    return row


def _txn(
    account: str,
    username: str,
    amount: int,
    day: date | None = None,
    txn_type: str = "direct_debit",
) -> str:
    """A confirmed settlement line.

    Returns:
        The id.
    """
    when = datetime(2099, 2, 28, tzinfo=UTC).date() if day is None else day
    with database() as db:
        row = Txn(
            account_id=UUID(account),
            booking_date=when,
            value_date=when,
            description_raw="COMPRA LOJA TESTE",
            description_norm="COMPRA LOJA TESTE",
            merchant_key="LOJA TESTE",
            txn_type=txn_type,
            amount_minor=amount,
            currency="EUR",
            fingerprint=uuid4().bytes,
            occurrence=0,
            confirmed_by=_user(db, username),
            confirmed_at=datetime(2099, 3, 1, tzinfo=UTC),
            updated_at=datetime(2099, 3, 1, tzinfo=UTC),
        )
        db.add(row)
        db.flush()
        return str(row.id)


def _user(db: DbSession, username: str) -> UUID:
    """The signed-in user.

    Returns:
        The id.
    """
    return db.scalars(select(AppUser.id).where(AppUser.username == username)).one()


def _statement_row(document: dict[str, object], statement_id: str) -> dict[str, object]:
    """One cashback statement.

    Returns:
        The row.
    """
    rows = document.get("statements")
    assert isinstance(rows, list)
    for row in rows:
        if isinstance(row, dict) and row.get("id") == statement_id:
            return row
    return {}


def _status(document: dict[str, object], statement_id: str) -> str:
    """One reconciliation status.

    Returns:
        The status, or an empty string.
    """
    rows = document.get("statements")
    assert isinstance(rows, list)
    for row in rows:
        if isinstance(row, dict) and row.get("id") == statement_id:
            return str(row.get("status"))
    return ""


def _delete_entry(entry: str) -> None:
    """Remove one cashback entry."""
    with database() as db:
        db.execute(delete(CashbackEntry).where(CashbackEntry.id == UUID(entry)))


def _wipe(program: str, inactive: str, statements: tuple[str, str, str]) -> None:
    """Remove the programmes and statements so the account can be deleted."""
    with database() as db:
        db.execute(delete(Statement).where(Statement.id.in_([UUID(item) for item in statements])))
        db.execute(
            delete(CashbackProgram).where(CashbackProgram.id.in_([UUID(program), UUID(inactive)]))
        )
