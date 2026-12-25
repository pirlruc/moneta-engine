"""Saving a rule refreshes an open inbox. An edited row and the ledger stay put."""

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from auth_support import database_url
from import_support import _CSV, _EXTRA, _household, _object
from ledger_support import call, count_of
from moneta.models import Job
from rule_lifecycle_support import _rule
from staging_flow import _pending, _stage
from staging_support import allocations_of


def test_reclassify_updates_an_unedited_row(account: tuple[TestClient, str]) -> None:
    """A saved rule changes a pending proposal and does not register the line."""
    with _household(account) as (client, _name, account_id):
        batch = _stage(client, account_id, _CSV.encode())
        before = _queued()
        _create(client)
        assert _queued() == before + 1
        status, text = call(client, "POST", f"/api/v1/imports/{batch}:reclassify")
        assert status == 200, text
        assert '"updated":1' in text or '"updated": 1' in text
        row = _pending(client, batch)
        stored = row.get("proposal")
        assert isinstance(stored, dict)
        assert stored.get("source") == "rule"
        listed, page = call(client, "GET", "/api/v1/transactions")
        assert listed == 200, page
        assert count_of(page) == 0


def test_an_edited_row_is_left_alone(account: tuple[TestClient, str]) -> None:
    """A person who edited a proposal keeps that proposal."""
    with _household(account) as (client, _name, account_id):
        batch = _stage(client, account_id, _EXTRA.encode())
        row = _pending(client, batch)
        edited, body = call(
            client,
            "PATCH",
            f"/api/v1/staging/rows/{row['id']}",
            {"allocations": allocations_of(row)},
        )
        assert edited == 200, body
        marked = _object(body)
        assert marked.get("edited") is True
        digest = marked.get("proposal_hash")
        _create(client)
        status, text = call(client, "POST", f"/api/v1/imports/{batch}:reclassify")
        assert status == 200, text
        again = _pending(client, batch)
        assert again.get("proposal_hash") == digest
        assert again.get("edited") is True


def _create(client: TestClient) -> None:
    """Save one rule that matches the synthetic purchase."""
    body = _rule(f"regra {uuid4().hex[:8]}")
    status, text = call(client, "POST", "/api/v1/rules", body)
    assert status == 201, text


def _queued() -> int:
    """Count refresh jobs still waiting.

    Returns:
        The count.
    """
    engine = create_engine(database_url())
    with Session(engine) as db:
        stmt = (
            select(func.count())
            .select_from(Job)
            .where(
                Job.kind == "reclassify_staging",
                Job.status == "queued",
            )
        )
        found = db.scalar(stmt)
    engine.dispose()
    if isinstance(found, int):
        return found
    return 0
