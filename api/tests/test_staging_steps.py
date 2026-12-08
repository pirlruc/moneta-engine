"""Sequences of skip, reopen, and confirm never register a line twice."""

from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

from auth_support import csrf, sign_in
from import_support import _CSV, _account, _clear, _txn_count, _upload
from staging_support import allocations_of, inbox

_STEPS = st.sampled_from(("skip", "reopen", "confirm"))


def test_a_sequence_registers_a_line_at_most_once(account: tuple[TestClient, str]) -> None:
    """Confirm works once, from pending. Skip and reopen do not write the ledger."""
    client, username = account
    sign_in(client, username)
    case = given(st.lists(_STEPS, max_size=5))(_examples)
    settings(max_examples=20, derandomize=True, deadline=None)(case)(client)


def _examples(client: TestClient, steps: list[str]) -> None:
    """Apply one generated sequence to a fresh upload."""
    before = _txn_count()
    created = _account(client)
    try:
        status, text = _upload(client, created, _CSV.encode())
        assert status == 201, text
        registered = _play(client, steps)
        assert _txn_count() - before == (1 if registered else 0)
    finally:
        _clear(created)


def _play(client: TestClient, steps: list[str]) -> bool:
    """Apply the steps to the one staged row.

    Returns:
        Whether a confirmation was accepted.
    """
    registered = False
    for step in steps:
        row = inbox(client)[0]
        status = row["status"]
        code = _apply(client, row, step)
        registered = registered or (step == "confirm" and code == 200)
        if status != "pending" and step == "confirm":
            assert code == 409
    return registered


def _apply(client: TestClient, row: dict[str, object], step: str) -> int:
    """Send one inbox action.

    Returns:
        The HTTP status.
    """
    if step == "skip":
        sent = client.post(
            "/api/v1/staging/rows:skip",
            json={"row_ids": [row["id"]], "reason": "other"},
            headers=csrf(client),
        )
        return int(sent.status_code)
    if step == "reopen":
        sent = client.post(f"/api/v1/staging/rows/{row['id']}:reopen", headers=csrf(client))
        return int(sent.status_code)
    sent = client.post(
        f"/api/v1/staging/rows/{row['id']}:confirm",
        json={"allocations": allocations_of(row), "proposal_hash": row["proposal_hash"]},
        headers=csrf(client),
    )
    return int(sent.status_code)
