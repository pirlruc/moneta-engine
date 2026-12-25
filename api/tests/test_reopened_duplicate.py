"""A person may register a line that looks like one already registered."""

from fastapi.testclient import TestClient

from import_support import _CSV, _household
from revert_support import confirmed, line, lines_of, overlapping, upload
from staging_flow import _cash, _drop, _kind, _post

_TWICE = _CSV + _CSV.splitlines()[1] + "\n"


def test_a_reopened_duplicate_can_be_confirmed(account: tuple[TestClient, str]) -> None:
    """It is registered as the next occurrence of the same line."""
    with _household(account) as (client, _, account_id):
        assert confirmed(client, upload(client, account_id)) == 200
        second = overlapping(client, account_id)
        _reopen(client, line(client, second))
        assert confirmed(client, second) == 200
        assert sorted(item.occurrence for item in lines_of(account_id)) == [0, 1]


def test_the_original_can_follow_its_reopened_copy(account: tuple[TestClient, str]) -> None:
    """The copy leaves the first occurrence to the row that came first."""
    with _household(account) as (client, _, account_id):
        first = upload(client, account_id)
        second = overlapping(client, account_id)
        _reopen(client, line(client, second))
        assert confirmed(client, second) == 200
        assert confirmed(client, first) == 200
        assert sorted(item.occurrence for item in lines_of(account_id)) == [0, 1]


def test_two_equal_withdrawals_are_both_registered(account: tuple[TestClient, str]) -> None:
    """Each cash mirror takes the occurrence of its withdrawal."""
    with _household(account) as (client, _, account_id):
        cash = _cash(client)
        try:
            batch = upload(client, account_id, _TWICE)
            for row_no in (0, 1):
                _kind(str(line(client, batch, row_no)["id"]), "withdrawal")
            assert confirmed(client, batch) == 200
            assert confirmed(client, batch, 1) == 200
        finally:
            _drop(cash)


def _reopen(client: TestClient, row: dict[str, object]) -> None:
    """Return a skipped row to the inbox."""
    assert _post(client, f"/api/v1/staging/rows/{row['id']}:reopen", None) == 200
