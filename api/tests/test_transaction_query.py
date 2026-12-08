"""Scope, split, and person filters, and the sum trigger."""

from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from auth_support import csrf, database_url
from import_support import _household, _object
from ledger_support import (
    bulk,
    call,
    cash_body,
    count_of,
    joint_attestation,
    label_of,
    part,
    put_parts,
    register,
)
from moneta.http import commit
from moneta.models import Allocation
from staging_flow import _cash, _drop


def test_a_subcategory_filter_matches(account: tuple[TestClient, str]) -> None:
    """A subcategory set on the current category is a list filter."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        _status, text = call(client, "GET", f"/api/v1/transactions/{txn_id}")
        created = client.post(
            f"/api/v1/categories/{label_of(text, 'category_id')}/subcategories",
            json={"code": f"s{uuid4().hex[:8]}", "label": {"pt-PT": "Casa"}},
            headers=csrf(client),
        )
        assert created.status_code == 201, created.text
        code = str(_object(str(created.text))["code"])
        sub_id = str(_object(str(created.text))["id"])
        bulk(client, {"ids": [txn_id], "subcategory_code": code})
        status, page = call(
            client,
            "GET",
            "/api/v1/transactions",
            params={"account_ids": account_id, "subcategory_ids": sub_id, "q": ""},
        )
        assert status == 200
        assert count_of(page) == 1


def test_a_split_and_a_link_are_filters(account: tuple[TestClient, str]) -> None:
    """Split and link flags select the line they describe."""
    with _household(account) as (client, _name, account_id):
        cash_id = _cash(client)
        try:
            left = register(client, account_id)
            put_parts(client, left, [part(-500), part(-550)], joint_attestation(client, -1050))
            _made, text = call(client, "POST", "/api/v1/transactions", cash_body(cash_id, -500))
            call(
                client,
                "POST",
                f"/api/v1/transactions/{left}/links",
                {"to_txn_id": str(_object(text)["id"]), "link_type": "refund"},
            )
            status, page = call(
                client,
                "GET",
                "/api/v1/transactions",
                params={
                    "account_ids": account_id,
                    "has_split": True,
                    "linked": True,
                    "source": "manual",
                },
            )
            assert status == 200
            assert count_of(page) == 1
        finally:
            _drop(cash_id)


def test_confirmed_by_filters(account: tuple[TestClient, str]) -> None:
    """The confirming person is a list filter."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        _status, text = call(client, "GET", f"/api/v1/transactions/{txn_id}")
        person = str(_object(text)["confirmed_by"])
        status, page = call(
            client,
            "GET",
            "/api/v1/transactions",
            params={"account_ids": account_id, "confirmed_by": person},
        )
        assert status == 200
        assert count_of(page) == 1


def test_the_sum_trigger_is_refused(account: tuple[TestClient, str]) -> None:
    """A commit that breaks the sum is allocation_sum_mismatch."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        engine = create_engine(database_url())
        with Session(engine) as db:
            row = db.scalars(select(Allocation).where(Allocation.txn_id == UUID(txn_id))).one()
            row.amount_minor = -1
            assert commit(db) == "allocation_sum_mismatch"
        engine.dispose()
