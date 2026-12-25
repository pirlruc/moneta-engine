"""An upload asks the database the same number of questions for 10 lines and for 200."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.engine import Engine

from import_support import _household, _upload
from pipeline_support import Line, confirm, csv_of, merchant, staged


def test_the_statement_count_does_not_grow_with_the_file(
    account: tuple[TestClient, str],
) -> None:
    """History, links, fees, duplicates, and inserts all work on sets."""
    shop = merchant()
    with _household(account) as (client, _name, account_id):
        known = [Line(date(2024, 1, 3 + day), f"COMPRA {shop}", -700) for day in range(3)]
        for row in staged(client, account_id, known):
            assert confirm(client, row, category="casa")[0] == 200
        small = _asked(client, account_id, _file(shop, date(2024, 2, 1), 10))
        large = _asked(client, account_id, _file(shop, date(2024, 3, 1), 200))
        assert small == large


def _file(shop: str, start: date, count: int) -> bytes:
    """Mix known and new purchases, refunds, foreign purchases with fees, and debits.

    Returns:
        The file bytes, with `count` lines.
    """
    kinds = [
        (f"COMPRA {shop}", -700, ""),
        (f"COMPRA {merchant()}", -1000, "11,00USD"),
        ("TAXA DE CONVERSAO", -10, ""),
        (f"DEV. COMPRA {shop}", 100, ""),
        (f"DD {merchant()}-1234567", -5000, ""),
    ]
    lines = [
        Line(start + timedelta(days=index // len(kinds) % 25), *kinds[index % len(kinds)])
        for index in range(count)
    ]
    return csv_of(lines)


def _asked(client: TestClient, account_id: str, data: bytes) -> int:
    """Count the statements one upload sends.

    Returns:
        The count.
    """
    with _counting() as seen:
        status, text = _upload(client, account_id, data)
    assert status == 201, text
    return len(seen)


@contextmanager
def _counting() -> Iterator[list[str]]:
    """Record every statement any engine sends.

    Yields:
        The statements.
    """
    seen: list[str] = []

    def note(_conn: object, _cursor: object, statement: str, *_rest: object) -> None:
        seen.append(statement)

    event.listen(Engine, "before_cursor_execute", note)
    try:
        yield seen
    finally:
        event.remove(Engine, "before_cursor_execute", note)
