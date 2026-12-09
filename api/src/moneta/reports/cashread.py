"""Read cash lines, cashback statements, and card settlement links."""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from moneta.models import Account, Allocation, CashbackProgram, Category, Statement, Txn
from moneta.reports.cashmath import card_status, cashback_gap, estimate, unexplained
from moneta.reports.columns import month_of, stamp
from moneta.reports.months import iter_months, month_end


@dataclass(frozen=True)
class _CashbackRow:
    """One statement's cashback figures."""

    statement_id: str
    period: str
    eligible: int
    reported: int
    estimated: int
    difference: int


def cash_document(
    db: DbSession,
    start: date,
    end: date,
    pending: tuple[int, int],
) -> dict[str, object]:
    """Withdrawals, itemized cash, and the lines in the period.

    Returns:
        One row per month, plus the cash lines.
    """
    withdrawn = _withdrawn(db, start, end)
    recorded = _recorded(db, start, end)
    months = [_cash_month(month, withdrawn, recorded) for month in iter_months(start, end)]
    return {"pending": _pending(pending), "months": months, "lines": _lines(db, start, end)}


def cashback_document(
    db: DbSession,
    program: CashbackProgram,
    year: int,
    pending: tuple[int, int],
) -> dict[str, object]:
    """One programme for one year.

    Returns:
        Statement rows, monthly totals, and the yearly reported total.
    """
    rows = _statements(db, program, year)
    return {
        "program": program.code,
        "year": year,
        "pending": _pending(pending),
        "statements": [_statement_row(row) for row in rows],
        "months": _cashback_months(rows),
        "cumulative_minor": sum(row.reported for row in rows),
    }


def find_program(db: DbSession, code: str, include_inactive: bool) -> CashbackProgram | None:
    """Return a programme the report is allowed to show.

    Returns:
        The programme, or None when it is missing or inactive.
    """
    found = db.scalars(select(CashbackProgram).where(CashbackProgram.code == code)).first()
    if found is None or (not found.active and not include_inactive):
        return None
    return found


def card_document(db: DbSession, pending: tuple[int, int]) -> dict[str, object]:
    """Every statement with its reconciliation status.

    Returns:
        The document.
    """
    return {"pending": _pending(pending), "statements": _cards(db)}


def _cash_month(
    month: date,
    withdrawn: dict[date, int],
    recorded: dict[date, int],
) -> dict[str, object]:
    """One month of cash.

    Returns:
        Withdrawals, recorded expenses, and what is still unexplained.
    """
    left = withdrawn.get(month, 0)
    spent = recorded.get(month, 0)
    return {
        "period": stamp(month),
        "withdrawals_minor": left,
        "recorded_minor": spent,
        "unexplained_minor": unexplained(left, spent),
    }


def _withdrawn(db: DbSession, start: date, end: date) -> dict[date, int]:
    """Positive withdrawal totals by month.

    Returns:
        The first of each month.
    """
    totals: dict[date, int] = {}
    stmt = select(Txn.value_date, Txn.amount_minor).where(
        Txn.txn_type == "withdrawal",
        Txn.value_date >= start,
        Txn.value_date <= end,
    )
    for day, amount in db.execute(stmt):
        totals[month_of(day)] = totals.get(month_of(day), 0) + abs(amount)
    return totals


def _recorded(db: DbSession, start: date, end: date) -> dict[date, int]:
    """Positive cash expenses by month.

    Returns:
        The first of each month.
    """
    totals: dict[date, int] = {}
    stmt = (
        select(Txn.value_date, Allocation.amount_minor)
        .join(Allocation, Allocation.txn_id == Txn.id)
        .join(Account, Account.id == Txn.account_id)
        .join(Category, Category.id == Allocation.category_id)
        .where(
            Account.kind == "cash",
            Category.kind == "expense",
            Txn.value_date >= start,
            Txn.value_date <= end,
        )
    )
    for day, amount in db.execute(stmt):
        totals[month_of(day)] = totals.get(month_of(day), 0) - amount
    return totals


def _lines(db: DbSession, start: date, end: date) -> list[dict[str, object]]:
    """Cash lines in the period.

    Returns:
        Date, merchant key, and the signed amount.
    """
    stmt = (
        select(Txn.value_date, Txn.merchant_key, Txn.amount_minor)
        .join(Account, Account.id == Txn.account_id)
        .where(Account.kind == "cash", Txn.value_date >= start, Txn.value_date <= end)
        .order_by(Txn.value_date, Txn.merchant_key)
    )
    return [
        {"value_date": day.isoformat(), "merchant_key": key, "amount_minor": amount}
        for day, key, amount in db.execute(stmt)
    ]


def _statements(db: DbSession, program: CashbackProgram, year: int) -> list[_CashbackRow]:
    """Statements of the programme account in one year.

    Returns:
        Eligible purchases, reported cashback, the estimate, and the gap.
    """
    if program.account_id is None:
        return []
    opening = date(year, 1, 1)
    closing = date(year, 12, 31)
    stmt = select(Statement).where(
        Statement.account_id == program.account_id,
        Statement.statement_date >= opening,
        Statement.statement_date <= closing,
    )
    return [_statement(row, program.default_rate_bp) for row in db.scalars(stmt)]


def _statement(row: Statement, rate: int | None) -> _CashbackRow:
    """One statement row.

    Returns:
        The figures. Reported cashback is zero when the statement omits it.
    """
    reported = 0 if row.cashback_reported_minor is None else row.cashback_reported_minor
    estimated = estimate(row.purchases_minor, rate)
    return _CashbackRow(
        str(row.id),
        stamp(month_of(row.statement_date)),
        abs(row.purchases_minor),
        reported,
        estimated,
        cashback_gap(reported, estimated),
    )


def _statement_row(row: _CashbackRow) -> dict[str, object]:
    """The JSON for one statement.

    Returns:
        The document.
    """
    return {
        "id": row.statement_id,
        "period": row.period,
        "eligible_minor": row.eligible,
        "reported_minor": row.reported,
        "estimated_minor": row.estimated,
        "difference_minor": row.difference,
    }


def _cashback_months(rows: list[_CashbackRow]) -> list[dict[str, object]]:
    """Add statement rows into months.

    Returns:
        Reported and estimated totals.
    """
    reported: dict[str, int] = {}
    estimated: dict[str, int] = {}
    for row in rows:
        reported[row.period] = reported.get(row.period, 0) + row.reported
        estimated[row.period] = estimated.get(row.period, 0) + row.estimated
    return [
        {"period": period, "reported_minor": reported[period], "estimated_minor": estimated[period]}
        for period in sorted(reported)
    ]


def _cards(db: DbSession) -> list[dict[str, object]]:
    """Reconciliation for every statement.

    Returns:
        The status and the difference.
    """
    stmt = (
        select(Statement.id, Statement.amount_debited_minor, Txn.amount_minor)
        .outerjoin(Txn, Txn.id == Statement.settlement_txn_id)
        .order_by(Statement.statement_date)
    )
    built: list[dict[str, object]] = []
    for statement_id, debited, settlement in db.execute(stmt):
        built.append(_card(statement_id, debited, settlement))
    return built


def _card(statement_id: UUID, debited: int, settlement: int | None) -> dict[str, object]:
    """One statement status.

    Returns:
        The document.
    """
    status, difference = card_status(debited, settlement)
    return {
        "id": str(statement_id),
        "status": status,
        "difference_minor": difference,
        "amount_debited_minor": debited,
    }


def _pending(figure: tuple[int, int]) -> dict[str, int]:
    """The pending count and total.

    Returns:
        The figure.
    """
    return {"count": figure[0], "total_minor": figure[1]}


def dashboard_unexplained(db: DbSession, month: date) -> int:
    """Unexplained cash for one month.

    Returns:
        Withdrawals minus itemized cash expenses.
    """
    start = date(month.year, month.month, 1)
    end = month_end(month)
    left = _withdrawn(db, start, end).get(start, 0)
    spent = _recorded(db, start, end).get(start, 0)
    return unexplained(left, spent)
