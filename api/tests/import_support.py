"""Helpers for the import tests. They do not register a line."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, func, select
from sqlalchemy.orm import Session

from auth_support import csrf, database_url, sign_in
from moneta.models import (
    Account,
    Allocation,
    AppUser,
    AuditLog,
    ImportBatch,
    ImportRow,
    ReclassifyItem,
    Scope,
    Txn,
    TxnLink,
)
from moneta_contracts.statements import ParsedLine
from moneta_ingest.fingerprint import row_fingerprint
from moneta_ingest.normalize import description_norm

_CSV = (
    "Data Movimento;Data Valor;Descrição;Transacção;Montante;Moeda;Saldo;Taxa Câmbio\n"
    "02-01-2024;02-01-2024;COMPRA LOJA TESTE;;-10,50;EUR;89,50;\n"
)
_EXTRA = (
    "Data Movimento;Data Valor;Descrição;Transacção;Montante;Moeda;Saldo;Taxa Câmbio\n"
    "02-01-2024;02-01-2024;COMPRA LOJA TESTE;;-10,50;EUR;89,50;\n"
    "05-01-2024;05-01-2024;COMPRA LOJA NOVA;;-2,00;EUR;87,50;\n"
)


@contextmanager
def _household(account: tuple[TestClient, str]) -> Iterator[tuple[TestClient, str, str]]:
    """Sign in, create an account, and remove it afterwards.

    Yields:
        The client, the username, and the account id.
    """
    client, username = account
    sign_in(client, username)
    created = _account(client)
    try:
        yield client, username, created
    finally:
        _clear(created)


def _object(text: str) -> dict[str, object]:
    """Read a JSON object.

    Returns:
        The object, or an empty one.
    """
    raw = json.loads(text)
    if not isinstance(raw, dict):
        return {}
    return {str(key): raw[key] for key in raw}


def _upload(client: TestClient, account_id: str, data: bytes) -> tuple[int, str]:
    """Post one file.

    Returns:
        The status code and the response text.
    """
    sent = client.post(
        "/api/v1/imports",
        data={"account_id": account_id},
        files={"file": ("mov.csv", data, "text/csv")},
        headers=csrf(client),
    )
    return int(sent.status_code), str(sent.text)


def _account(client: TestClient) -> str:
    """Create a scope and a checking account.

    Returns:
        The account id.
    """
    code = f"s{uuid4().hex[:8]}"
    scope = client.post(
        "/api/v1/scopes",
        json={"code": code, "label": {"pt-PT": "Conjunta", "en": "Joint"}, "kind": "joint"},
        headers=csrf(client),
    )
    assert scope.status_code == 201, scope.text
    created = client.post(
        "/api/v1/accounts",
        json={
            "name": "Conta teste",
            "kind": "checking",
            "institution": "Bankinter",
            "currency": "EUR",
            "default_scope_code": code,
        },
        headers=csrf(client),
    )
    assert created.status_code == 201, created.text
    return str(created.json()["id"])


def _same_fingerprint(account_id: str, username: str) -> None:
    """Insert the registered line the CSV will hash to."""
    line = ParsedLine(
        row_no=1,
        booking_date=date(2024, 1, 2),
        value_date=date(2024, 1, 2),
        description="COMPRA LOJA TESTE",
        amount_minor=-1050,
        currency="EUR",
        balance_after_minor=8950,
    )
    digest = row_fingerprint(account_id, line, description_norm(line.description))
    _confirmed(account_id, username, digest, 8950)


def _ledger_line(account_id: str, username: str) -> None:
    """Insert a confirmed line with no balance. The upload is a different file."""
    _confirmed(account_id, username, b"\x01" * 32, None)


def _confirmed(account_id: str, username: str, digest: bytes, balance: int | None) -> None:
    """Insert one confirmed line. It is not part of an upload."""
    with _session() as db:
        db.add(
            Txn(
                account_id=account_id,
                booking_date=datetime(2024, 1, 2, tzinfo=UTC).date(),
                value_date=datetime(2024, 1, 2, tzinfo=UTC).date(),
                description_raw="COMPRA LOJA TESTE",
                description_norm="COMPRA LOJA TESTE",
                merchant_key="LOJA TESTE",
                txn_type="purchase",
                amount_minor=-1050,
                currency="EUR",
                balance_after_minor=balance,
                fingerprint=digest,
                occurrence=0,
                confirmed_by=_user(db, username),
                confirmed_at=datetime(2024, 1, 3, tzinfo=UTC),
                updated_at=datetime(2024, 1, 3, tzinfo=UTC),
            )
        )
        db.commit()


def _edited_line(account_id: str, username: str, batch_id: str) -> None:
    """Insert a registered line of this batch that changed after confirmation."""
    with _session() as db:
        user = _user(db, username)
        db.add(
            Txn(
                account_id=account_id,
                batch_id=batch_id,
                booking_date=datetime(2024, 1, 2, tzinfo=UTC).date(),
                value_date=datetime(2024, 1, 2, tzinfo=UTC).date(),
                description_raw="COMPRA LOJA TESTE",
                description_norm="COMPRA LOJA TESTE",
                merchant_key="LOJA TESTE",
                txn_type="purchase",
                amount_minor=-1050,
                currency="EUR",
                fingerprint=b"\x02" * 32,
                occurrence=0,
                confirmed_by=user,
                confirmed_at=datetime(2024, 1, 3, tzinfo=UTC),
                updated_at=datetime(2024, 2, 3, tzinfo=UTC),
            )
        )
        db.commit()


def _user(db: Session, username: str) -> UUID:
    """Return the user id.

    Returns:
        The id.
    """
    return db.scalars(select(AppUser.id).where(AppUser.username == username)).one()


def _txn_count() -> int:
    """Count registered lines."""
    with _session() as db:
        return int(db.scalar(select(func.count()).select_from(Txn)) or 0)


def _txn_count_for(account_id: str) -> int:
    """Count registered lines of one account that came from an upload."""
    with _session() as db:
        stmt = (
            select(func.count())
            .select_from(Txn)
            .where(
                Txn.account_id == account_id,
                Txn.batch_id.is_not(None),
            )
        )
        return int(db.scalar(stmt) or 0)


def _rows(batch_id: str) -> int:
    """Count inbox rows of one batch."""
    with _session() as db:
        stmt = select(func.count()).select_from(ImportRow).where(ImportRow.batch_id == batch_id)
        return int(db.scalar(stmt) or 0)


def _batches(account_id: str) -> int:
    """Count batches of one account."""
    with _session() as db:
        stmt = (
            select(func.count())
            .select_from(ImportBatch)
            .where(
                ImportBatch.account_id == account_id,
            )
        )
        return int(db.scalar(stmt) or 0)


def drop_lines(db: Session, txn_ids: list[UUID]) -> None:
    """Delete lines and the rows that point at them."""
    if not txn_ids:
        return
    db.execute(delete(ReclassifyItem).where(ReclassifyItem.txn_id.in_(txn_ids)))
    db.execute(delete(AuditLog).where(AuditLog.entity_id.in_(txn_ids)))
    db.execute(delete(TxnLink).where(TxnLink.from_txn_id.in_(txn_ids)))
    db.execute(delete(TxnLink).where(TxnLink.to_txn_id.in_(txn_ids)))
    db.execute(delete(Allocation).where(Allocation.txn_id.in_(txn_ids)))
    db.execute(delete(Txn).where(Txn.id.in_(txn_ids)))


def _clear(account_id: str) -> None:
    """Remove the rows this module inserted."""
    with _session() as db:
        batches = list(
            db.scalars(select(ImportBatch.id).where(ImportBatch.account_id == account_id)),
        )
        txn_ids = list(db.scalars(select(Txn.id).where(Txn.account_id == account_id)))
        if batches:
            mirrors = db.scalars(select(Txn.id).where(Txn.batch_id.in_(batches)))
            txn_ids = list({*txn_ids, *mirrors})
        if batches:
            db.execute(delete(ImportRow).where(ImportRow.batch_id.in_(batches)))
        drop_lines(db, txn_ids)
        db.execute(delete(ImportBatch).where(ImportBatch.account_id == account_id))
        row = db.get(Account, account_id)
        scope_id = None if row is None else row.default_scope_id
        db.execute(delete(Account).where(Account.id == account_id))
        if scope_id is not None:
            db.execute(delete(Scope).where(Scope.id == scope_id))
        db.commit()


def _session() -> Session:
    """Open a session on the test database."""
    engine = create_engine(database_url())
    return Session(engine)
