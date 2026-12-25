"""A purchase and its fee of one file are one decision."""

from datetime import date

from fastapi.testclient import TestClient

from import_support import _household
from json_support import document
from pipeline_support import (
    Line,
    confirm,
    merchant,
    proposal,
    staged,
)

_START = date(2024, 3, 1)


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
