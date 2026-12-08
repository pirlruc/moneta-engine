"""A scope change on a registered line needs the per-scope summary."""

from uuid import uuid4

from fastapi.testclient import TestClient

from import_support import _household, _object
from ledger_support import bulk, call, code_of, part, put_parts, register
from staging_support import scope_id


def test_moving_scope_without_an_attestation_writes_nothing(
    account: tuple[TestClient, str],
) -> None:
    """The stored scope stays when the summary is missing."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        _status, before = call(client, "GET", f"/api/v1/transactions/{txn_id}")
        code, _other = _scope(client)
        status, text = put_parts(client, txn_id, [{**part(-1050), "scope_code": code}])
        assert status == 409
        assert code_of(text) == "attestation_mismatch"
        _again, after = call(client, "GET", f"/api/v1/transactions/{txn_id}")
        assert after == before


def test_a_matching_attestation_moves_the_scope(account: tuple[TestClient, str]) -> None:
    """The new scope is stored when the summary matches."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        code, other = _scope(client)
        status, text = put_parts(
            client,
            txn_id,
            [{**part(-1050), "scope_code": code}],
            _summary(other, -1050),
        )
        assert status == 200, text
        assert other in text
        again, kept = put_parts(client, txn_id, [{**part(-1050), "scope_code": code}])
        assert again == 200, kept
        same, unchanged = bulk(client, {"ids": [txn_id], "scope_code": code})
        assert same == 200, unchanged


def test_a_bulk_scope_change_checks_the_summary(account: tuple[TestClient, str]) -> None:
    """Bulk update refuses a wrong total and accepts the recomputed one."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        code, other = _scope(client)
        _refused(client, txn_id, code, None)
        _refused(client, txn_id, code, _summary(other, -1))
        status, text = bulk(
            client,
            {"ids": [txn_id], "scope_code": code, "attestation": _summary(other, -1050)},
        )
        assert status == 200, text
        _status, detail = call(client, "GET", f"/api/v1/transactions/{txn_id}")
        assert other in detail


def test_a_split_across_two_scopes_names_both(account: tuple[TestClient, str]) -> None:
    """Each scope the line touches is one row, and the line counts once."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        joint = scope_id(client, "joint")
        code, other = _scope(client)
        summary = {
            "by_scope": [
                {"scope_id": joint, "count": 1, "total_minor": -500},
                {"scope_id": other, "count": 1, "total_minor": -550},
            ],
            "total_count": 1,
            "total_minor": -1050,
        }
        parts = [part(-500), {**part(-550), "scope_code": code}]
        status, text = put_parts(client, txn_id, parts, summary)
        assert status == 200, text


def _refused(client: TestClient, txn_id: str, code: str, summary: dict[str, object] | None) -> None:
    """A bulk scope change without a matching summary writes nothing.

    Returns:
        Nothing.
    """
    body: dict[str, object] = {"ids": [txn_id], "scope_code": code}
    if summary is not None:
        body["attestation"] = summary
    status, text = bulk(client, body)
    assert status == 409
    assert code_of(text) == "attestation_mismatch"


def _scope(client: TestClient) -> tuple[str, str]:
    """Create a second joint scope. The code is synthetic.

    Returns:
        The code and the id.
    """
    code = f"s{uuid4().hex[:8]}"
    status, text = call(
        client,
        "POST",
        "/api/v1/scopes",
        {"code": code, "label": {"pt-PT": "Ambito teste", "en": "Test scope"}, "kind": "joint"},
    )
    assert status == 201, text
    return code, str(_object(text)["id"])


def _summary(scope: str, total: int) -> dict[str, object]:
    """One scope holding the whole line.

    Returns:
        The attestation.
    """
    return {
        "by_scope": [{"scope_id": scope, "count": 1, "total_minor": total}],
        "total_count": 1,
        "total_minor": total,
    }
