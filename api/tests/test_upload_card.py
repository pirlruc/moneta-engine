"""A card statement is staged as printed, whatever the dates of its lines."""

from fastapi.testclient import TestClient
from sqlalchemy import select

from import_support import _household, _object, _session
from moneta.models import ImportBatch, ImportRow
from moneta_ingest.synthetic_pdf import movement, statement_of
from upload_support import send_file


def test_a_line_dated_before_the_statement_period_is_imported(
    account: tuple[TestClient, str],
) -> None:
    """Every real statement has such a line, so it is staged like the others."""
    lines = (
        movement("28/12/2023", "COMPRA ANTERIOR", ("-", "10,00", "110,00")),
        movement("06/01/2024", "COMPRA NO PERIODO", ("-", "10,00", "120,00")),
    )
    with _household(account) as (client, _username, created):
        data = statement_of(lines, "120,00", "-")
        status, text = send_file(client, created, data, "statement.pdf")
        assert status == 201, text
        batch = str(_object(text)["id"])
        with _session() as db:
            start = db.scalars(
                select(ImportBatch.period_start).where(ImportBatch.id == batch)
            ).one()
            days = db.scalars(select(ImportRow.value_date).where(ImportRow.batch_id == batch)).all()
    assert [str(day) for day in sorted(map(str, days))] == ["2023-12-28", "2024-01-06"]
    assert str(start) == "2024-01-05"
