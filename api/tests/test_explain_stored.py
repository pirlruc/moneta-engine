"""Explain reads what was stored, and reads history as the pipeline does. Synthetic only."""

from collections.abc import Iterator
from datetime import date
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from import_support import _household
from json_support import document, nested
from ledger_support import call
from model_support import fit, forget
from moneta.models import ImportRow
from pipeline_support import Line, confirm, confirmed, merchant, session, staged


@pytest.fixture(autouse=True)
def fixture_clean() -> Iterator[None]:
    """Start and end with no jobs, no runs, and nothing fitted."""
    forget()
    yield
    forget()


def test_the_stored_history_does_not_move(account: tuple[TestClient, str]) -> None:
    """A line keeps the history it was proposed with, whatever is confirmed later."""
    shop = merchant()
    with _household(account) as (client, _name, account_id):
        confirmed(client, account_id, shop, 3, category="casa")
        txn_id = _bought(client, account_id, shop, date(2024, 4, 2))
        for day in (date(2024, 3, 25), date(2024, 3, 26)):
            _bought(client, account_id, shop, day)
        body = _explained(client, txn_id)
        assert body["step"] == "history"
        assert nested(body["history"])["count"] == 3


def test_a_line_with_nothing_stored_reads_two_years(account: tuple[TestClient, str]) -> None:
    """Lines older than one year still vote, as they do when a file is imported."""
    shop = merchant()
    with _household(account) as (client, _name, account_id):
        confirmed(client, account_id, shop, 3, category="casa")
        txn_id = _bought(client, account_id, shop, date(2025, 9, 1))
        with session() as db:
            where = ImportRow.txn_id == UUID(txn_id)
            db.execute(update(ImportRow).where(where).values(explanation=None))
            db.commit()
        body = _explained(client, txn_id)
        assert body["step"] == "history"
        assert nested(body["history"])["count"] == 3


def test_the_api_runs_no_model(account: tuple[TestClient, str]) -> None:
    """A model that happens to be in memory adds nothing to a line proposed without one."""
    with _household(account) as (client, _name, account_id):
        txn_id = _bought(client, account_id, merchant(), date(2024, 4, 2))
        fit()
        assert _explained(client, txn_id)["model"] is None


def _bought(client: TestClient, account_id: str, shop: str, day: date) -> str:
    """Upload and confirm one purchase as proposed.

    Returns:
        The line id.
    """
    (row,) = staged(client, account_id, [Line(day, f"COMPRA {shop}", -900)])
    status, text = confirm(client, row)
    assert status == 200, text
    ids = document(text)["txn_ids"]
    assert isinstance(ids, list)
    return str(ids[0])


def _explained(client: TestClient, txn_id: str) -> dict[str, object]:
    """Read the explanation of a line.

    Returns:
        The body.
    """
    status, text = call(client, "GET", f"/api/v1/transactions/{txn_id}/explain")
    assert status == 200, text
    return document(text)
