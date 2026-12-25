"""A refresh builds the same input as the import. Each test fails when an input is empty."""

from datetime import date

from fastapi.testclient import TestClient

from import_support import _household, _ledger_line
from ledger_support import call
from pipeline_support import (
    Line,
    confirmed,
    merchant,
    proposal,
    rows_of,
    staged,
)
from refresh_support import refreshed


def test_a_refresh_keeps_what_the_import_proposed(account: tuple[TestClient, str]) -> None:
    """The import and the refresh build the same input, so no hash changes."""
    shop = merchant()
    with _household(account) as (client, _name, account_id):
        confirmed(client, account_id, shop, 3, category="casa")
        lines = [*_abroad(merchant()), Line(date(2024, 4, 2), f"COMPRA {shop}", -900)]
        lines.append(Line(date(2024, 4, 3), f"DEV. COMPRA {shop}", 100))
        before = staged(client, account_id, lines)
        status, text = call(client, "POST", f"/api/v1/imports/{before[0]['batch_id']}:reclassify")
        assert status == 200, text
        refreshed()
        after = rows_of(client, str(before[0]["batch_id"]))
        assert [_kept(row) for row in after] == [_kept(row) for row in before]


def test_a_refresh_keeps_the_duplicate_warning(account: tuple[TestClient, str]) -> None:
    """A row that looks like a registered line still says so after a refresh."""
    with _household(account) as (client, name, account_id):
        _ledger_line(account_id, name)
        line = Line(date(2024, 1, 2), "COMPRA LOJA TESTE", -1050)
        (row,) = staged(client, account_id, [line])
        warned = proposal(row)["possible_duplicate_of"]
        assert warned
        call(client, "POST", f"/api/v1/imports/{row['batch_id']}:reclassify")
        refreshed()
        (again,) = rows_of(client, str(row["batch_id"]))
        assert proposal(again)["possible_duplicate_of"] == warned


def _kept(row: dict[str, object]) -> tuple[object, object, object]:
    """Return what a refresh must not change."""
    return row["proposal_hash"], row["group_id"], proposal(row).get("link")


def _abroad(shop: str) -> list[Line]:
    """A foreign purchase and its conversion fee."""
    bought = Line(date(2024, 3, 30), f"COMPRA {shop}", -1000, "11,00USD")
    return [bought, Line(date(2024, 3, 30), "TAXA DE CONVERSAO", -10)]
