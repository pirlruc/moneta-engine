"""Import history reads the inbox. It does not register a line."""

from datetime import date
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from auth_support import database
from import_support import _CSV, _EXTRA, _household, _object, _upload
from moneta.models import ImportBatch

_BYTES = _CSV.encode()


def test_an_anonymous_history_is_refused(account: tuple[TestClient, str]) -> None:
    """A signed-out caller cannot list or read a batch."""
    client, _username = account
    listed = client.get("/api/v1/imports")
    missing = client.get(f"/api/v1/imports/{uuid4()}")
    assert listed.status_code == 401
    assert missing.status_code == 401


def test_a_staged_file_is_listed_and_readable(account: tuple[TestClient, str]) -> None:
    """The page names the file and the live pending count."""
    with _household(account) as (client, _username, created):
        uploaded = _object(_upload(client, created, _BYTES)[1])
        listed = _page(client, created)
        opened = client.get("/api/v1/imports")
        assert listed["next_cursor"] is None
        assert str(uploaded["id"]) in str(opened.text)
        detail = _object(str(client.get(f"/api/v1/imports/{uploaded['id']}").text))
        assert detail["file_name"] == "mov.csv"
        assert detail["pending"] == 1
        assert detail["lines"] == 1
        assert detail["account_id"] == created


def test_two_files_page_without_overlap(account: tuple[TestClient, str]) -> None:
    """A cursor returns the older upload and stops."""
    with _household(account) as (client, _username, created):
        first = _object(_upload(client, created, _BYTES)[1])["id"]
        second = _object(_upload(client, created, _EXTRA.encode())[1])["id"]
        sent = client.get(f"/api/v1/imports?account_id={created}&limit=1")
        page = _object(str(sent.text))
        nxt = page["next_cursor"]
        assert isinstance(nxt, str)
        rest = client.get(f"/api/v1/imports?account_id={created}&limit=1&cursor={nxt}")
        body = str(rest.text)
        opened = str(sent.text)
        assert rest.status_code == 200
        assert '"next_cursor":null' in body
        assert (str(first) in opened) != (str(second) in opened)
        assert (str(first) in body) != (str(first) in opened)
        assert (str(second) in body) != (str(second) in opened)


def test_an_unknown_batch_and_cursor_are_refused(account: tuple[TestClient, str]) -> None:
    """A missing id is 404 and a bad cursor is 422."""
    with _household(account) as (client, _username, created):
        missing = client.get(f"/api/v1/imports/{uuid4()}")
        bad = client.get(f"/api/v1/imports?account_id={created}&cursor=nope")
        empty = client.get(f"/api/v1/imports?account_id={created}&cursor={uuid4()}")
        assert missing.status_code == 404
        assert bad.status_code == 422
        assert empty.status_code == 200
        assert '"items":[]' in str(empty.text)


def test_a_stored_period_is_an_iso_date(account: tuple[TestClient, str]) -> None:
    """A period bound is returned as a date."""
    with _household(account) as (client, _username, created):
        uploaded = _object(_upload(client, created, _BYTES)[1])
        _period(str(uploaded["id"]))
        detail = _object(str(client.get(f"/api/v1/imports/{uploaded['id']}").text))
        assert detail["period_start"] == "2024-01-02"
        assert detail["period_end"] == "2024-01-05"


def test_a_non_count_and_an_empty_period_read_as_empty(account: tuple[TestClient, str]) -> None:
    """A stored flag is not a count, and a blank period stays null."""
    with _household(account) as (client, _username, created):
        uploaded = _object(_upload(client, created, _BYTES)[1])
        _blank(str(uploaded["id"]))
        detail = _object(str(client.get(f"/api/v1/imports/{uploaded['id']}").text))
        assert detail["possible_duplicates"] == 0
        assert detail["period_start"] is None
        assert detail["period_end"] is None


def _page(client: TestClient, account_id: str, extra: str = "") -> dict[str, object]:
    """GET the history for one account.

    Returns:
        The JSON object.
    """
    suffix = f"&{extra}" if extra else ""
    sent = client.get(f"/api/v1/imports?account_id={account_id}{suffix}")
    assert sent.status_code == 200, sent.text
    return _object(str(sent.text))


def _period(batch_id: str) -> None:
    """Store a period on one batch."""
    with database() as db:
        row = db.get(ImportBatch, UUID(batch_id))
        assert row is not None
        row.period_start = date(2024, 1, 2)
        row.period_end = date(2024, 1, 5)


def _blank(batch_id: str) -> None:
    """Clear the stored count and the period on one batch."""
    with database() as db:
        row = db.get(ImportBatch, UUID(batch_id))
        assert row is not None
        row.stats = {"possible_duplicates": "no"}
        row.period_start = None
        row.period_end = None
