"""A registered line says which rule labelled it, and keeps the foreign amount."""

from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session as DbSession

from auth_support import database_url
from import_support import _CSV, _household, _object
from ledger_support import call
from moneta.models import Allocation, ImportBatch, ImportRow, Rule, Txn
from rule_lifecycle_support import _rule
from staging_flow import _confirm, _pending, _rewrite, _stage

_FOREIGN = (
    "Data Movimento;Data Valor;Descrição;Transacção;Montante;Moeda;Saldo;Taxa Câmbio\n"
    '02-01-2024;02-01-2024;COMPRA LOJA TESTE;-12,00USD;-10,50;EUR;89,50;"1,0950 (EUR/USD)"\n'
)


def test_a_confirmed_line_names_its_rule(account: tuple[TestClient, str]) -> None:
    """The allocation keeps the rule and the version that proposed it."""
    with _household(account) as (client, _, account_id):
        status, text = call(client, "POST", "/api/v1/rules", _rule(f"prov {account_id}"))
        assert status == 201, text
        rule_id = UUID(str(_object(text)["id"]))
        _register(client, account_id, _CSV)
        with _read() as db:
            part = db.scalars(
                select(Allocation).join(Txn).where(Txn.account_id == account_id)
            ).one()
            version = db.scalars(select(Rule.version).where(Rule.id == rule_id)).one()
            assert (part.rule_id, part.rule_version) == (rule_id, version)


def test_a_model_proposal_keeps_its_model_version(account: tuple[TestClient, str]) -> None:
    """The version stored at staging reaches the allocation."""
    with _household(account) as (client, _, account_id):
        batch_id = _stage(client, account_id, _CSV.encode())
        row_id = str(_pending(client, batch_id)["id"])
        _rewrite(row_id, "proposal", "source", "model")
        with _read() as db:
            row = db.get(ImportRow, UUID(row_id))
            assert row is not None
            row.explanation = {"step": "model", "model_version": "m-7"}
            db.commit()
        assert _confirm(client, _pending(client, batch_id)) == 200
        with _read() as db:
            part = db.scalars(
                select(Allocation).join(Txn).where(Txn.account_id == account_id)
            ).one()
            assert part.model_version == "m-7"


def test_a_staged_row_keeps_why_it_was_proposed(account: tuple[TestClient, str]) -> None:
    """The step that decided is stored, without the rule trace."""
    with _household(account) as (client, _, account_id):
        batch_id = _stage(client, account_id, _CSV.encode())
        row_id = UUID(str(_pending(client, batch_id)["id"]))
        with _read() as db:
            row = db.get(ImportRow, row_id)
            assert row is not None
            assert row.explanation is not None
            assert row.explanation["step"] == (row.proposal or {})["source"]


def test_a_foreign_amount_reaches_the_line(account: tuple[TestClient, str]) -> None:
    """The original amount, its currency, and the rate are copied."""
    with _household(account) as (client, _, account_id):
        _register(client, account_id, _FOREIGN)
        with _read() as db:
            line = db.scalars(select(Txn).where(Txn.account_id == account_id)).one()
            assert line.original_amount_minor == -1200
            assert line.original_currency == "USD"
            assert line.fx_rate == Decimal("1.095")


def test_a_finished_batch_records_when(account: tuple[TestClient, str]) -> None:
    """The batch is done and dated."""
    with _household(account) as (client, _, account_id):
        batch_id = _register(client, account_id, _CSV)
        with _read() as db:
            batch = db.get(ImportBatch, UUID(batch_id))
            assert batch is not None
            assert batch.status == "done"
            assert batch.done_at is not None


def _register(client: TestClient, account_id: str, data: str) -> str:
    """Upload one line and confirm it.

    Returns:
        The batch id.
    """
    batch_id = _stage(client, account_id, data.encode())
    assert _confirm(client, _pending(client, batch_id)) == 200
    return batch_id


@contextmanager
def _read() -> Iterator[DbSession]:
    """A session on the test database."""
    engine = create_engine(database_url())
    with DbSession(engine) as db:
        yield db
    engine.dispose()
