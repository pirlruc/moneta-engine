"""Stage, confirm, and revert files for the revert tests."""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session as DbSession

from auth_support import csrf, database_url
from import_support import _CSV, _EXTRA, _object
from moneta.models import ImportBatch, ImportRow, Txn
from staging_flow import _confirm, _rows, _stage

_OTHER = _CSV + "09-01-2024;09-01-2024;COMPRA LOJA OUTRA;;-3,00;EUR;86,50;\n"


def upload(client: TestClient, account_id: str, data: str = _CSV) -> str:
    """Stage one synthetic file.

    Returns:
        The batch id.
    """
    return _stage(client, account_id, data.encode())


def overlapping(client: TestClient, account_id: str) -> str:
    """Stage a second file whose first line is also in the first.

    Returns:
        The batch id.
    """
    return upload(client, account_id, _EXTRA)


def line(client: TestClient, batch_id: str, row_no: int = 0) -> dict[str, object]:
    """Read one inbox row by its position in the file.

    Returns:
        The row document.
    """
    return sorted(_rows(client, batch_id), key=lambda item: str(item["row_no"]))[row_no]


def confirmed(client: TestClient, batch_id: str, row_no: int = 0) -> int:
    """Confirm one row.

    Returns:
        The status code.
    """
    return _confirm(client, line(client, batch_id, row_no))


def revert(client: TestClient, batch_id: str) -> dict[str, object]:
    """Revert a batch without force.

    Returns:
        The response document.
    """
    sent = client.post(f"/api/v1/imports/{batch_id}:revert", headers=csrf(client))
    assert sent.status_code == 200, sent.text
    return _object(str(sent.text))


@contextmanager
def reading() -> Iterator[DbSession]:
    """A session on the test database, committed when the block ends.

    Yields:
        The session.
    """
    engine = create_engine(database_url())
    with DbSession(engine) as db:
        yield db
        db.commit()
    engine.dispose()


def stored(row: dict[str, object]) -> ImportRow:
    """Read an inbox row as committed.

    Returns:
        The row.
    """
    with reading() as db:
        found = db.get(ImportRow, UUID(str(row["id"])))
        assert found is not None
        db.expunge(found)
    return found


def lines_of(account_id: str) -> list[Txn]:
    """Return the registered lines of one account.

    Returns:
        The lines, oldest date first.
    """
    with reading() as db:
        stmt = select(Txn).where(Txn.account_id == account_id).order_by(Txn.value_date)
        found = list(db.scalars(stmt))
        db.expunge_all()
    return found


def batch_state(batch_id: str) -> tuple[str, bool]:
    """Return the status of a batch and whether it is dated as done.

    Returns:
        The status and the flag.
    """
    with reading() as db:
        batch = db.get(ImportBatch, UUID(batch_id))
        assert batch is not None
        return batch.status, batch.done_at is not None
