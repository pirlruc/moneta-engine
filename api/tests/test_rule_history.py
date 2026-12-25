"""History, a linker, and an older rule version on one explanation."""

from datetime import date
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select

from import_support import _household
from ledger_support import call
from moneta.models import Allocation
from moneta.rules.scan_rows import linked_ids
from rule_lifecycle_support import _archive, _saved
from staging_flow import _cash, _drop
from test_rule_windows import _action_of, _buy, _match_of
from test_worker import _db

_WHEN = date(2024, 1, 2)


def test_history_a_link_and_a_stale_rule_are_explained(
    account: tuple[TestClient, str],
) -> None:
    """Explain names a linker, a repeated merchant, and an older rule version."""
    with _household(account) as (client, _name, _account):
        cash_id, first, rule_id = _explained(client)
        status, text = call(client, "GET", f"/api/v1/transactions/{first}/explain")
        with _db() as db:
            assert linked_ids(db, [UUID(first)])
        _drop(cash_id)
        assert status == 200, text
        flat = text.replace(" ", "")
        assert '"step":"linker"' in flat
        assert '"stale_rule_version":true' in flat
        assert '"history":{"count":' in flat
        assert rule_id in text


def _explained(client: TestClient) -> tuple[str, str, str]:
    """Four lines, one link, and three archived rules.

    Returns:
        The cash account, the explained line, and the matching rule.
    """
    cash_id = _cash(client)
    first = _buy(client, cash_id, -101, "2024-01-03")
    second = _buy(client, cash_id, -202, "2024-01-04")
    _buy(client, cash_id, -303, "2024-01-05")
    _buy(client, cash_id, -404, "2024-01-06")
    linked, link_text = call(
        client,
        "POST",
        f"/api/v1/transactions/{first}/links",
        {"to_txn_id": second, "link_type": "refund"},
    )
    assert linked == 201, link_text
    rule_id, _text = _saved(client)
    _archive(client, rule_id)
    _cite(first, rule_id)
    skipped, _body = _saved(client)
    _archive(client, skipped)
    _action_of(skipped, {"type": "nope"})
    broken, _saved_text = _saved(client)
    _archive(client, broken)
    _match_of(broken, {"all": [{"field": "description", "op": "regex", "value": "("}]})
    return cash_id, first, rule_id


def _cite(txn_id: str, rule_id: str) -> None:
    """Point a part at an older version of a rule."""
    with _db() as db:
        part = db.scalars(select(Allocation).where(Allocation.txn_id == UUID(txn_id))).one()
        part.rule_id = UUID(rule_id)
        part.rule_version = 0
