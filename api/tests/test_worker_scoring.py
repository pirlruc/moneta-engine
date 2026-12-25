"""The worker scores with the model, and the API only asks it to."""

from collections.abc import Iterator
from datetime import date
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from import_support import _household
from json_support import document, nested
from ledger_support import call
from model_support import VERSION, fit, forget
from moneta.jobs.memory import reset_memory
from moneta.models import Allocation, ImportRow
from pipeline_support import Line, confirm, merchant, proposal, rows_of, session, staged
from refresh_support import refreshed, waiting


@pytest.fixture(autouse=True)
def fixture_clean() -> Iterator[None]:
    """Start and end with no jobs, no runs, and nothing fitted."""
    forget()
    yield
    forget()


def test_a_refresh_in_the_worker_scores_with_the_model(
    account: tuple[TestClient, str],
) -> None:
    """The row, its stored explanation, the ledger, and explain all name the model."""
    with _household(account) as (client, _name, account_id):
        line = Line(date(2024, 4, 2), f"COMPRA {merchant()}", -900)
        (row,) = staged(client, account_id, [line])
        fit()
        _reclassify(client, str(row["batch_id"]))
        refreshed()
        (scored,) = rows_of(client, str(row["batch_id"]))
        assert proposal(scored)["source"] == "model"
        why = _stored(str(row["id"]))
        assert (why["step"], why["model_version"]) == ("model", VERSION)
        scopes = nested(why["model"])["scopes"]
        assert isinstance(scopes, list)
        assert len(scopes) == 2
        reset_memory()
        status, text = confirm(client, scored)
        assert status == 200, text
        ids = document(text)["txn_ids"]
        assert isinstance(ids, list)
        _explains_the_model(client, str(ids[0]))


def test_reclassify_only_queues(account: tuple[TestClient, str]) -> None:
    """The answer counts the rows and names the job. Nothing is rewritten in the API."""
    with _household(account) as (client, _name, account_id):
        line = Line(date(2024, 4, 2), f"COMPRA {merchant()}", -900)
        (row,) = staged(client, account_id, [line])
        fit()
        answer = _reclassify(client, str(row["batch_id"]))
        (after,) = rows_of(client, str(row["batch_id"]))
        assert after["proposal_hash"] == row["proposal_hash"]
        assert answer["updated"] == 1
        assert answer["job_id"]
        assert [item["batch_id"] for item in waiting()] == [row["batch_id"]]
        confirm(client, after)
        assert _reclassify(client, str(row["batch_id"])) == {"updated": 0, "job_id": None}


def _reclassify(client: TestClient, batch_id: str) -> dict[str, object]:
    """Ask for a refresh.

    Returns:
        The answer.
    """
    status, text = call(client, "POST", f"/api/v1/imports/{batch_id}:reclassify")
    assert status == 200, text
    return document(text)


def _explains_the_model(client: TestClient, txn_id: str) -> None:
    """Explain reads the stored scores, and the allocation keeps the version."""
    status, text = call(client, "GET", f"/api/v1/transactions/{txn_id}/explain")
    assert status == 200, text
    body = document(text)
    assert body["step"] == "model"
    assert nested(body["model"])["version"] == VERSION
    with session() as db:
        stmt = select(Allocation.model_version).where(Allocation.txn_id == UUID(txn_id))
        assert db.scalars(stmt).all() == [VERSION]


def _stored(row_id: str) -> dict[str, object]:
    """Read the explanation stored on an inbox row.

    Returns:
        The document.
    """
    with session() as db:
        found = db.get_one(ImportRow, UUID(row_id)).explanation
    assert found is not None
    return found
