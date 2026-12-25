"""Registered purchases, statements, and fees reach an import."""

from datetime import date, timedelta
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import delete

from import_support import _clear, _household
from json_support import document
from moneta.models import Account, Statement, TxnLink
from pipeline_support import (
    Line,
    card_account,
    confirm,
    confirmed,
    merchant,
    parts,
    proposal,
    session,
    staged,
)

_START = date(2024, 3, 1)


def test_a_direct_debit_finds_its_statement(account: tuple[TestClient, str]) -> None:
    """Statements and card debit names: the debit points at the statement it pays."""
    name = merchant().replace("LOJA", "CARD")
    with _household(account) as (client, _name, account_id):
        card = card_account(client)
        statement = _statement(card, name, 5000)
        try:
            line = Line(date(2024, 3, 20), f"DD {name}-1234567", -5000)
            (row,) = staged(client, account_id, [line])
            assert proposal(row)["source"] == "linker"
            assert proposal(row)["link"] == {"type": "card_settlement", "statement_id": statement}
            assert parts(row)[0]["category_code"] == "cartao_credito"
        finally:
            _forget_statement(statement, card)
            _clear(card)


def test_a_refund_copies_a_registered_purchase(account: tuple[TestClient, str]) -> None:
    """Links: a registered purchase is the parent of a later refund."""
    shop = merchant()
    with _household(account) as (client, _name, account_id):
        (bought,) = confirmed(client, account_id, shop, 1, category="casa")
        line = Line(date(2024, 4, 1), f"DEV. COMPRA {shop}", 500)
        (row,) = staged(client, account_id, [line])
        assert proposal(row)["source"] == "linker"
        assert proposal(row)["link"] == {"type": "refund", "parent_txn_id": bought}
        assert parts(row)[0]["category_code"] == "casa"


def test_a_fee_finds_a_registered_purchase(account: tuple[TestClient, str]) -> None:
    """Links and prior fees: a merchant that carried a fee before can carry one again."""
    shop = merchant()
    with _household(account) as (client, _name, account_id):
        early, late = confirmed(client, account_id, shop, 2, category="casa")
        _fee_link(early)
        line = Line(_START + timedelta(weeks=1), "TAXA DE CONVERSAO", -7)
        (row,) = staged(client, account_id, [line])
        assert proposal(row)["link"] == {"type": "fx_fee", "parent_txn_id": late}
        assert parts(row)[0]["category_code"] == "casa"


def test_a_purchase_and_its_fee_are_confirmed_together(account: tuple[TestClient, str]) -> None:
    """Group: the fee follows the purchase of the same file, and neither goes alone."""
    shop = merchant()
    with _household(account) as (client, _name, account_id):
        bought, fee = staged(client, account_id, _abroad(shop))
        assert bought["group_id"] == bought["id"]
        assert fee["group_id"] == bought["id"]
        assert proposal(fee)["link"] == {"type": "fx_fee", "parent_row_id": bought["id"]}
        alone, text = confirm(client, bought)
        assert alone == 422, text
        assert document(text)["code"] == "group_incomplete"
        both, text = confirm(client, bought, members=[fee])
        assert both == 200, text


def _abroad(shop: str) -> list[Line]:
    """A foreign purchase and its conversion fee."""
    bought = Line(date(2024, 3, 30), f"COMPRA {shop}", -1000, "11,00USD")
    return [bought, Line(date(2024, 3, 30), "TAXA DE CONVERSAO", -10)]


def _statement(card: str, debit_name: str, amount: int) -> str:
    """Store one unsettled statement of a card and name the card's debit."""
    with session() as db:
        db.get_one(Account, UUID(card)).settlement_merchant_key = debit_name
        statement = Statement(
            account_id=UUID(card),
            period_start=date(2024, 2, 1),
            period_end=date(2024, 2, 29),
            statement_date=date(2024, 3, 1),
            due_date=date(2024, 3, 21),
            previous_balance_minor=0,
            purchases_minor=amount,
            payments_minor=0,
            new_balance_minor=amount,
            amount_debited_minor=amount,
        )
        db.add(statement)
        db.commit()
        return str(statement.id)


def _forget_statement(statement: str, card: str) -> None:
    """Remove the statement and the debit name."""
    with session() as db:
        db.execute(delete(Statement).where(Statement.id == UUID(statement)))
        db.get_one(Account, UUID(card)).settlement_merchant_key = None
        db.commit()


def _fee_link(purchase: str) -> None:
    """Record that a purchase carried a conversion fee. The line stands for its own fee."""
    with session() as db:
        db.add(
            TxnLink(
                from_txn_id=UUID(purchase),
                to_txn_id=UUID(purchase),
                link_type="fx_fee",
                created_by="auto",
            )
        )
        db.commit()
