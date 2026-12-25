"""A refund finds its purchase in a file of several years. Synthetic rows only."""

from datetime import date, timedelta

from fastapi.testclient import TestClient

from import_support import _household
from json_support import nested
from pipeline_support import Line, confirm, merchant, proposal, rows_of, staged


def test_an_early_refund_keeps_its_purchase(account: tuple[TestClient, str]) -> None:
    """Twenty later purchases of the same shop do not push the refunded one out."""
    shop = merchant()
    with _household(account) as (client, _name, account_id):
        bought = Line(date(2024, 1, 5), f"COMPRA {shop}", -5000)
        for row in staged(client, account_id, [bought, *_later(shop)]):
            status, text = confirm(client, row)
            assert status == 200, text
        refunds = [
            Line(date(2024, 1, 10), f"DEV. COMPRA {shop}", 5000),
            Line(date(2025, 1, 10), f"DEV. COMPRA {shop}", 100),
        ]
        early, late = staged(client, account_id, refunds)
        found = rows_of(client, str(early["batch_id"]))
        assert len(found) == 2
        assert nested(proposal(early)["link"])["type"] == "refund"
        assert nested(proposal(late)["link"])["type"] == "refund"


def _later(shop: str) -> list[Line]:
    """Twenty-five small purchases, a year after the large one."""
    start = date(2024, 12, 1)
    return [Line(start + timedelta(days=index), f"COMPRA {shop}", -200) for index in range(25)]
