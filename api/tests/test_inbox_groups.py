"""A confirmation group is confirmed or skipped as one, and every member is named."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from fastapi.testclient import TestClient

from auth_support import csrf
from import_support import _EXTRA, _household, _object, _txn_count_for
from staging_flow import _rows, _share, _stage
from staging_support import allocations_of


@dataclass(frozen=True)
class Pair:
    """Two staged lines that belong to one confirmation group."""

    client: TestClient
    account_id: str
    first: dict[str, object]
    second: dict[str, object]

    def confirm(self, members: list[dict[str, object]] | None) -> tuple[int, dict[str, object]]:
        """Confirm the first line, naming these other members.

        Returns:
            The status code and the response document.
        """
        body: dict[str, object] = {
            "allocations": allocations_of(self.first),
            "proposal_hash": self.first["proposal_hash"],
        }
        if members is not None:
            body["members"] = members
        return _send(self.client, f"/api/v1/staging/rows/{self.first['id']}:confirm", body)

    def set_aside(self, row_ids: list[object]) -> tuple[int, dict[str, object]]:
        """Skip these lines.

        Returns:
            The status code and the response document.
        """
        body: dict[str, object] = {"row_ids": row_ids, "reason": "other"}
        return _send(self.client, "/api/v1/staging/rows:skip", body)


def test_a_group_confirm_names_every_member(account: tuple[TestClient, str]) -> None:
    """A member the person did not send is not registered."""
    with _pair(account) as pair:
        status, body = pair.confirm(None)
        assert (status, body["code"]) == (422, "group_incomplete")
        assert _txn_count_for(pair.account_id) == 0


def test_a_member_that_changed_is_refused(account: tuple[TestClient, str]) -> None:
    """The hash of every member is compared, and the refusal names the row."""
    with _pair(account) as pair:
        status, body = pair.confirm([{"row_id": pair.second["id"], "proposal_hash": "0" * 64}])
        assert (status, body["code"]) == (409, "proposal_changed")
        assert body["row_id"] == pair.second["id"]
        assert body["proposal"] == pair.second["proposal"]
        assert _txn_count_for(pair.account_id) == 0


def test_a_named_group_is_registered(account: tuple[TestClient, str]) -> None:
    """Both lines are registered by one request."""
    with _pair(account) as pair:
        status, body = pair.confirm([_named(pair.first), _named(pair.second)])
        assert status == 200, body
        assert _txn_count_for(pair.account_id) == 2


def test_a_member_named_twice_is_invalid(account: tuple[TestClient, str]) -> None:
    """The list is a set of rows."""
    with _pair(account) as pair:
        status, body = pair.confirm([_named(pair.second), _named(pair.second)])
        assert (status, body["code"]) == (422, "invalid_body")


def test_a_row_outside_the_group_is_a_conflict(account: tuple[TestClient, str]) -> None:
    """A member list cannot widen what one confirm registers."""
    with _pair(account) as pair:
        stranger = dict(_named(pair.second))
        stranger["row_id"] = "00000000-0000-4000-8000-000000000000"
        status, body = pair.confirm([_named(pair.second), stranger])
        assert (status, body["code"]) == (409, "conflict")
        assert _txn_count_for(pair.account_id) == 0


def test_skipping_one_member_is_refused(account: tuple[TestClient, str]) -> None:
    """A group is not left half decided."""
    with _pair(account) as pair:
        status, body = pair.set_aside([pair.first["id"]])
        assert (status, body["code"]) == (422, "group_incomplete")
        status, body = pair.set_aside([pair.first["id"], pair.second["id"]])
        assert status == 200, body


def _named(row: dict[str, object]) -> dict[str, object]:
    """The identity and hash of one row."""
    return {"row_id": row["id"], "proposal_hash": row["proposal_hash"]}


def _send(client: TestClient, path: str, body: dict[str, object]) -> tuple[int, dict[str, object]]:
    """Post one JSON body.

    Returns:
        The status code and the response document.
    """
    sent = client.post(path, json=body, headers=csrf(client))
    return int(sent.status_code), _object(str(sent.text))


@contextmanager
def _pair(account: tuple[TestClient, str]) -> Iterator[Pair]:
    """Two staged lines in one group, removed afterwards."""
    with _household(account) as (client, _, account_id):
        batch_id = _stage(client, account_id, _EXTRA.encode())
        first, second = _rows(client, batch_id)
        _share(str(first["id"]), str(second["id"]))
        yield Pair(client, account_id, first, second)
