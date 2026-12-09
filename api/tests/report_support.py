"""Shared fixtures for the report routes. Amounts are synthetic."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from auth_support import csrf, database
from import_support import _household, drop_lines
from ledger_support import cash_body
from moneta.models import Account, Txn


def cash_account(client: TestClient) -> str:
    """Create a cash account.

    Returns:
        The account id.
    """
    sent = client.post(
        "/api/v1/accounts",
        json={"name": "Caixa teste", "kind": "cash", "institution": "Home", "currency": "EUR"},
        headers=csrf(client),
    )
    assert sent.status_code == 201, sent.text
    return str(body(sent.text)["id"])


@dataclass(frozen=True)
class Line:
    """One cash line a report test registers."""

    account_id: str
    category: str
    amount: int
    day: str
    scope: str = "joint"
    txn_type: str = "purchase"
    description: str = "COMPRA LOJA CASA"


def buy(client: TestClient, account_id: str, category: str, amount: int, day: str) -> None:
    """Register one joint cash line."""
    post(client, Line(account_id, category, amount, day))


def post(client: TestClient, line: Line) -> None:
    """Register one cash line."""
    payload = cash_body(line.account_id, line.amount)
    payload["value_date"] = line.day
    payload["booking_date"] = line.day
    payload["txn_type"] = line.txn_type
    payload["description"] = line.description
    payload["allocations"] = [part(line.amount, line.scope, line.category)]
    sent = client.post("/api/v1/transactions", json=payload, headers=csrf(client))
    assert sent.status_code == 201, sent.text


def part(amount: int, scope: str, category: str) -> dict[str, object]:
    """One allocation.

    Returns:
        The allocation.
    """
    return {
        "scope_code": scope,
        "category_code": category,
        "amount_minor": amount,
        "source": "manual",
    }


def drop_cash(account_id: str) -> None:
    """Delete a cash account and its lines."""
    with database() as db:
        ids = list(db.scalars(select(Txn.id).where(Txn.account_id == UUID(account_id))))
        drop_lines(db, ids)
        db.execute(delete(Account).where(Account.id == UUID(account_id)))


@contextmanager
def kept(account: tuple[TestClient, str]) -> Iterator[tuple[TestClient, str, str, str]]:
    """Yield a signed-in household and delete the cash account afterwards.

    Yields:
        The client, the username, the checking account, and the cash account.
    """
    with _household(account) as (client, username, checking):
        cash = cash_account(client)
        try:
            yield client, username, checking, cash
        finally:
            drop_cash(cash)


def body(text: str) -> dict[str, object]:
    """Read a JSON object.

    Returns:
        The object, or an empty one.
    """
    raw = json.loads(text)
    if not isinstance(raw, dict):
        return {}
    return {str(key): raw[key] for key in raw}


def read(client: TestClient, path: str) -> dict[str, object]:
    """GET a report.

    Returns:
        The JSON object.
    """
    sent = client.get(path)
    assert sent.status_code == 200, sent.text
    return body(str(sent.text))


def number(document: dict[str, object], key: str) -> int:
    """Read one integer field.

    Returns:
        The value.
    """
    value = document.get(key)
    assert isinstance(value, int)
    return value


def category_amount(document: dict[str, object], code: str) -> int:
    """Read one category's spending on the dashboard.

    Returns:
        Zero when the category is absent.
    """
    rows = document.get("categories")
    assert isinstance(rows, list)
    for row in rows:
        if isinstance(row, dict) and row.get("code") == code:
            amount = row.get("amount_minor")
            assert isinstance(amount, int)
            return amount
    return 0
