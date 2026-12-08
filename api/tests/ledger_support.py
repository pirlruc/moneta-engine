"""Helpers for the registered-line tests. They confirm a synthetic inbox row."""

from collections.abc import Mapping
from uuid import uuid4

from fastapi.testclient import TestClient

from auth_support import csrf
from import_support import _CSV, _object
from staging_flow import _pending, _stage
from staging_support import allocations_of, scope_id


def register(client: TestClient, account_id: str) -> str:
    """Confirm the synthetic checking-account line.

    Returns:
        The transaction id.
    """
    batch = _stage(client, account_id, _CSV.encode())
    row = _pending(client, batch)
    sent = client.post(
        f"/api/v1/staging/rows/{row['id']}:confirm",
        json={"allocations": allocations_of(row), "proposal_hash": row["proposal_hash"]},
        headers=csrf(client),
    )
    assert sent.status_code == 200, sent.text
    return _first(sent.text)


def joint_attestation(client: TestClient, total: int) -> dict[str, object]:
    """The summary for one line whose parts all sit on the seeded joint scope.

    Returns:
        The attestation document.
    """
    return {
        "by_scope": [{"scope_id": scope_id(client, "joint"), "count": 1, "total_minor": total}],
        "total_count": 1,
        "total_minor": total,
    }


def part(amount: int) -> dict[str, object]:
    """One allocation the contract accepts.

    Returns:
        The allocation.
    """
    return {
        "scope_code": "joint",
        "category_code": "varias",
        "amount_minor": amount,
        "source": "manual",
    }


def cash_body(account_id: str, amount: int) -> dict[str, object]:
    """A cash entry. The description is synthetic.

    Returns:
        The request body.
    """
    return {
        "account_id": account_id,
        "booking_date": "2024-01-03",
        "value_date": "2024-01-03",
        "description": "COMPRA LOJA CASA",
        "amount_minor": amount,
        "currency": "EUR",
        "txn_type": "purchase",
        "allocations": [part(amount)],
    }


def bulk(client: TestClient, body: Mapping[str, object]) -> tuple[int, str]:
    """Post one bulk label change.

    Returns:
        The status code and the response text.
    """
    return call(client, "POST", "/api/v1/transactions:bulk-update", body)


def put_parts(
    client: TestClient,
    txn_id: str,
    parts: list[dict[str, object]],
    attestation: Mapping[str, object] | None = None,
) -> tuple[int, str]:
    """Replace the parts of one line.

    Returns:
        The status code and the response text.
    """
    payload: dict[str, object] = {"allocations": parts}
    if attestation is not None:
        payload["attestation"] = dict(attestation)
    return call(client, "PUT", f"/api/v1/transactions/{txn_id}/allocations", payload)


def make_tag(client: TestClient) -> tuple[str, str]:
    """Create a tag with a unique name.

    Returns:
        The tag name and its id.
    """
    name = f"t{uuid4().hex[:8]}"
    created = client.post(
        "/api/v1/tags",
        json={"name": name, "kind": "trip"},
        headers=csrf(client),
    )
    assert created.status_code == 201, created.text
    return name, str(_object(str(created.text))["id"])


def call(
    client: TestClient,
    method: str,
    path: str,
    body: Mapping[str, object] | None = None,
    params: Mapping[str, object] | None = None,
) -> tuple[int, str]:
    """Send one request.

    Returns:
        The status code and the response text.
    """
    headers = csrf(client)
    if method == "GET":
        sent = client.get(path, params=params, headers=headers)
    elif method == "DELETE":
        sent = client.delete(path, headers=headers)
    elif method == "PUT":
        sent = client.put(path, json=body, headers=headers)
    elif method == "PATCH":
        sent = client.patch(path, json=body, headers=headers)
    else:
        sent = client.post(path, json=body, headers=headers)
    return int(sent.status_code), str(sent.text)


def code_of(text: str) -> str:
    """Read a problem code.

    Returns:
        The code, or an empty string.
    """
    value = _object(text).get("code")
    if isinstance(value, str):
        return value
    return ""


def label_of(text: str, key: str) -> str:
    """Read one field of the first allocation.

    Returns:
        The field, or an empty string.
    """
    raw = _object(text).get("allocations")
    if not isinstance(raw, list) or not raw or not isinstance(raw[0], dict):
        return ""
    copied = {str(name): raw[0][name] for name in raw[0]}
    value = copied.get(key)
    if isinstance(value, str):
        return value
    return ""


def count_of(text: str) -> int:
    """Count the items on a page.

    Returns:
        The count.
    """
    raw = _object(text).get("items")
    if isinstance(raw, list):
        return len(raw)
    return 0


def _first(text: str) -> str:
    """Read the first transaction id.

    Returns:
        The id.

    Raises:
        AssertionError: The body has no transaction id.
    """
    raw = _object(text).get("txn_ids")
    if isinstance(raw, list) and raw:
        return str(raw[0])
    message = "no transaction"
    raise AssertionError(message)
