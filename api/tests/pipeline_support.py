"""Synthetic files and decisions for the tests of the pipeline input. No real data."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from auth_support import database_url
from import_support import _upload
from json_support import document, documents, nested
from ledger_support import call

_START = date(2024, 3, 1)
_HEADER = "Data Movimento;Data Valor;Descrição;Transacção;Montante;Moeda;Saldo;Taxa Câmbio\n"


@dataclass(frozen=True)
class Line:
    """One row of a synthetic export. The amount is in cents."""

    day: date
    text: str
    cents: int
    original: str = ""


def csv_of(lines: Sequence[Line]) -> bytes:
    """Write lines as a checking export. Each balance is different.

    Returns:
        The file bytes.
    """
    rows = [_HEADER]
    for index, line in enumerate(lines):
        shown = line.day.strftime("%d-%m-%Y")
        balance = f"{100000 + index},00"
        sign = "-" if line.cents < 0 else ""
        money = f"{sign}{abs(line.cents) // 100},{abs(line.cents) % 100:02}"
        rows.append(f"{shown};{shown};{line.text};{line.original};{money};EUR;{balance};\n")
    return "".join(rows).encode()


def merchant() -> str:
    """Name a shop that no other test uses. Letters only, so that no token is dropped.

    Returns:
        The name.
    """
    letters = uuid4().hex[:10]
    return "LOJA " + "".join(chr(ord("A") + int(char, 16)) for char in letters)


def staged(client: TestClient, account_id: str, lines: Sequence[Line]) -> list[dict[str, object]]:
    """Upload lines and read the rows of the new batch.

    Returns:
        The rows, in file order.
    """
    status, text = _upload(client, account_id, csv_of(lines))
    assert status == 201, text
    return rows_of(client, str(document(text)["id"]))


def rows_of(client: TestClient, batch_id: str) -> list[dict[str, object]]:
    """Read the pending rows of a batch.

    Returns:
        The rows, in file order.
    """
    status, text = call(
        client, "GET", "/api/v1/staging/rows", params={"batch_id": batch_id, "limit": 200}
    )
    assert status == 200, text
    found = documents(document(text)["items"])
    return sorted(found, key=lambda row: int(str(row["row_no"])))


def proposal(row: dict[str, object]) -> dict[str, object]:
    """Return the proposal of a row."""
    return nested(row["proposal"])


def parts(row: dict[str, object]) -> list[dict[str, object]]:
    """Return the proposed allocations of a row."""
    return documents(proposal(row)["allocations"])


def confirm(
    client: TestClient,
    row: dict[str, object],
    *,
    category: str | None = None,
    scope: str | None = None,
    members: Sequence[dict[str, object]] = (),
) -> tuple[int, str]:
    """Confirm a row, first changing its category or scope when asked to.

    Returns:
        The status and the body.
    """
    path = f"/api/v1/staging/rows/{row['id']}"
    if category is not None or scope is not None:
        row = _relabelled(client, row, category, scope)
    body: dict[str, object] = {
        "allocations": parts(row),
        "proposal_hash": row["proposal_hash"],
    }
    if members:
        body["members"] = [
            {"row_id": item["id"], "proposal_hash": item["proposal_hash"]} for item in members
        ]
    return call(client, "POST", f"{path}:confirm", body)


def _relabelled(
    client: TestClient,
    row: dict[str, object],
    category: str | None,
    scope: str | None,
) -> dict[str, object]:
    """Edit every part of a row.

    Returns:
        The edited row.
    """
    changed = [dict(part) for part in parts(row)]
    for part in changed:
        part["category_code"] = category or part["category_code"]
        part["scope_code"] = scope or part["scope_code"]
    path = f"/api/v1/staging/rows/{row['id']}"
    status, text = call(client, "PATCH", path, {"allocations": changed})
    assert status == 200, text
    return document(text)


def session() -> Session:
    """Open a database session that closes its connection with it.

    Returns:
        The session.
    """
    return Session(create_engine(database_url(), poolclass=NullPool))


def confirmed(
    client: TestClient,
    account_id: str,
    shop: str,
    count: int,
    *,
    category: str | None = None,
    scope: str | None = None,
) -> Sequence[str]:
    """Upload and confirm weekly purchases of one shop.

    Returns:
        The registered line ids, oldest first.
    """
    lines = [Line(_START + timedelta(weeks=week), f"COMPRA {shop}", -700) for week in range(count)]
    found: list[str] = []
    for row in staged(client, account_id, lines):
        status, text = confirm(client, row, category=category, scope=scope)
        assert status == 200, text
        ids = document(text)["txn_ids"]
        assert isinstance(ids, list)
        found.append(str(ids[0]))
    return found


def post(client: TestClient, path: str, body: dict[str, object]) -> dict[str, object]:
    """Create something through its route."""
    status, text = call(client, "POST", path, body)
    assert status == 201, text
    return document(text)


def card_account(client: TestClient) -> str:
    """Create a card account with a default scope of its own."""
    code = f"c{uuid4().hex[:8]}"
    scope: dict[str, object] = {"code": code, "label": {"pt-PT": "Cartao"}, "kind": "joint"}
    post(client, "/api/v1/scopes", scope)
    body: dict[str, object] = {
        "name": f"Cartao {uuid4().hex[:6]}",
        "kind": "credit_card",
        "institution": "Teste",
        "currency": "EUR",
        "default_scope_code": code,
    }
    return str(post(client, "/api/v1/accounts", body)["id"])


def personal_scope(client: TestClient) -> str:
    """Create a member and their personal scope."""
    member = post(client, "/api/v1/members", {"display_name": "Pessoa B", "kind": "adult"})
    code = f"p{uuid4().hex[:8]}"
    body: dict[str, object] = {
        "code": code,
        "label": {"pt-PT": "Pessoal"},
        "kind": "personal",
        "member_id": member["id"],
    }
    post(client, "/api/v1/scopes", body)
    return code
