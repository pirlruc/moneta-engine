"""A revert gives back the lines that other files skipped because of it."""

from fastapi.testclient import TestClient

from import_support import _household
from revert_support import (
    _OTHER,
    batch_state,
    confirmed,
    line,
    overlapping,
    revert,
    stored,
    upload,
)
from staging_flow import _post


def test_a_skipped_duplicate_returns_to_the_inbox(account: tuple[TestClient, str]) -> None:
    """The real line of the second file does not disappear with the first."""
    with _household(account) as (client, _, account_id):
        first = upload(client, account_id)
        second = overlapping(client, account_id)
        assert line(client, second)["status"] == "skipped"
        body = revert(client, first)
        assert (body["reopened_count"], body["unlinked_count"]) == (1, 0)
        row = stored(line(client, second))
        assert (row.status, row.skip_reason) == ("pending", None)
        assert (row.duplicate_of_row_id, row.duplicate_of_txn_id) == (None, None)


def test_a_finished_batch_opens_again(account: tuple[TestClient, str]) -> None:
    """The line was skipped as registered. Once it is not, it awaits a decision."""
    with _household(account) as (client, _, account_id):
        first = upload(client, account_id)
        assert confirmed(client, first) == 200
        second = overlapping(client, account_id)
        assert confirmed(client, second, 1) == 200
        assert batch_state(second) == ("done", True)
        assert revert(client, first)["reopened_count"] == 1
        assert batch_state(second) == ("open", False)
        assert confirmed(client, second) == 200


def test_only_one_of_two_copies_is_reopened(account: tuple[TestClient, str]) -> None:
    """The second copy is now a duplicate of the first."""
    with _household(account) as (client, _, account_id):
        first = upload(client, account_id)
        second = overlapping(client, account_id)
        third = upload(client, account_id, _OTHER)
        assert revert(client, first)["reopened_count"] == 1
        kept = stored(line(client, third))
        assert kept.status == "skipped"
        assert str(kept.duplicate_of_row_id) == line(client, second)["id"]


def test_a_skip_a_person_decided_stays(account: tuple[TestClient, str]) -> None:
    """Only the pointer to the removed line goes."""
    with _household(account) as (client, _, account_id):
        first = upload(client, account_id)
        second = overlapping(client, account_id)
        row_id = str(line(client, second)["id"])
        assert _post(client, f"/api/v1/staging/rows/{row_id}:reopen", None) == 200
        body: dict[str, object] = {"row_ids": [row_id], "reason": "other"}
        assert _post(client, "/api/v1/staging/rows:skip", body) == 200
        assert revert(client, first)["reopened_count"] == 0
        row = stored(line(client, second))
        assert (row.status, row.duplicate_of_row_id) == ("skipped", None)


def test_a_reverted_file_can_be_imported_again(account: tuple[TestClient, str]) -> None:
    """The hash of a reverted batch is free."""
    with _household(account) as (client, _, account_id):
        first = upload(client, account_id)
        assert confirmed(client, first) == 200
        revert(client, first)
        assert upload(client, account_id) != first
