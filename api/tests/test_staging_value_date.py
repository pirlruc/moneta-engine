"""An upload fills the date the inbox sorts on."""

from datetime import date
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session as DbSession

from auth_support import database_url
from import_support import _CSV, _household, _upload
from moneta.models import ImportBatch, ImportRow


def test_a_staged_row_keeps_its_value_date(account: tuple[TestClient, str]) -> None:
    """The column matches the parsed document."""
    with _household(account) as (client, _username, created):
        status, text = _upload(client, created, _CSV.encode())
        assert status == 201, text
        assert _dates(UUID(created)) == [date(2024, 1, 2)]


def _dates(account_id: UUID) -> list[date | None]:
    """The value dates of the account's inbox rows."""
    engine = create_engine(database_url())
    stmt = (
        select(ImportRow.value_date).join(ImportBatch).where(ImportBatch.account_id == account_id)
    )
    with DbSession(engine) as db:
        found = list(db.scalars(stmt))
    engine.dispose()
    return found
