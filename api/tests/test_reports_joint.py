"""Joint and member reports add confirmed lines and count pending ones."""

import json
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from auth_support import csrf, database
from import_support import _CSV, _household, _object, _upload, drop_lines
from ledger_support import cash_body
from moneta.models import Account, Scope, Txn

_FROM = "2099-03-01"
_TO = "2099-07-31"


def test_legacy_mode_omits_health(account: tuple[TestClient, str]) -> None:
    """Health spending changes the corrected total and not the legacy total."""
    with _household(account) as (client, _username, _checking):
        cash = _cash(client)
        try:
            _health(client, cash)
        finally:
            _drop_cash(cash)


def test_a_pending_row_is_counted_and_not_added(account: tuple[TestClient, str]) -> None:
    """An uploaded line changes the pending figure and not the joint total."""
    with _household(account) as (client, _username, checking):
        before = _get(client, "joint", "corrected", "month", ("2024-01-01", "2024-01-31"))
        status, text = _upload(client, checking, _CSV.encode())
        assert status == 201, text
        after = _get(client, "joint", "corrected", "month", ("2024-01-01", "2024-01-31"))
        assert _pending(after)[0] - _pending(before)[0] == 1
        assert _pending(after)[1] - _pending(before)[1] == -1050
        assert _total(after) == _total(before)


def test_a_member_receives_half_of_joint_spending(account: tuple[TestClient, str]) -> None:
    """An even share is half the joint total, and health is omitted in legacy mode."""
    with _household(account) as (client, _username, _checking):
        cash = _cash(client)
        try:
            _half(client, cash)
        finally:
            _drop_cash(cash)


def test_a_missing_member_and_a_reversed_period_are_refused(
    account: tuple[TestClient, str],
) -> None:
    """An unknown member is 404 and a reversed period is 422."""
    client, _username = account
    anonymous = client.get(f"/api/v1/reports/joint?from={_FROM}&to={_TO}")
    assert anonymous.status_code == 401
    with _household(account) as (client, _username, _checking):
        missing = client.get(f"/api/v1/reports/members/{uuid4()}?from={_FROM}&to={_TO}")
        reversed_period = client.get("/api/v1/reports/joint?from=2099-04-01&to=2099-03-01")
        assert missing.status_code == 404
        assert reversed_period.status_code == 422


def _health(client: TestClient, cash: str) -> None:
    """Register house and health lines and compare the two modes."""
    before_corrected = _get(client, "joint", "corrected", "month")
    before_legacy = _get(client, "joint", "legacy", "month")
    _buy(client, cash, "varias", -1000, "2099-03-04")
    _buy(client, cash, "saude", -200, "2099-03-05")
    _buy(client, cash, "varias", -100, "2099-07-06")
    corrected = _get(client, "joint", "corrected", "month")
    legacy = _get(client, "joint", "legacy", "month")
    assert _total(corrected) - _total(before_corrected) == 1300
    assert _total(legacy) - _total(before_legacy) == 1100
    assert "2099-H1" in _periods(_get(client, "joint", "corrected", "semester"))
    assert "2099-H2" in _periods(_get(client, "joint", "corrected", "semester"))
    assert "2099" in _periods(_get(client, "joint", "corrected", "year"))


def _half(client: TestClient, cash: str) -> None:
    """Register an even share and compare the member deltas."""
    member, scope = _adult(client, "Membro Fixturea", f"p{uuid4().hex[:8]}")
    other, _scope = _adult(client, "Membro Fixtureb", f"p{uuid4().hex[:8]}")
    _shares(client, member, other)
    before = _member(client, member, "corrected")
    before_legacy = _member(client, member, "legacy")
    _buy(client, cash, "varias", -1000, "2099-03-04")
    _buy(client, cash, "saude", -200, "2099-03-05")
    _income(client, cash, scope, 800)
    corrected = _member(client, member, "corrected")
    legacy = _member(client, member, "legacy")
    assert _field(corrected, "share_minor") - _field(before, "share_minor") == 600
    assert _field(legacy, "share_minor") - _field(before_legacy, "share_minor") == 500
    assert _field(corrected, "received_minor") - _field(before, "received_minor") == 800
    assert _field(corrected, "difference_minor") - _field(before, "difference_minor") == 200


def _drop_cash(account_id: str) -> None:
    """Remove the cash lines so the test user can be deleted."""
    with database() as db:
        ids = list(db.scalars(select(Txn.id).where(Txn.account_id == UUID(account_id))))
        drop_lines(db, ids)
        db.execute(delete(Account).where(Account.id == UUID(account_id)))


def _cash(client: TestClient) -> str:
    """Create a cash account.

    Returns:
        The account id.
    """
    sent = client.post(
        "/api/v1/accounts",
        json={"name": "Caixa teste", "kind": "cash", "institution": "Home", "currency": "EUR"},
        headers=csrf(client),
    )
    assert sent.status_code == 201, sent.text
    return str(_object(sent.text)["id"])


def _buy(client: TestClient, account_id: str, category: str, amount: int, day: str) -> None:
    """Register one joint cash line."""
    body = cash_body(account_id, amount)
    body["value_date"] = day
    body["booking_date"] = day
    body["allocations"] = [_part(amount, "joint", category)]
    sent = client.post("/api/v1/transactions", json=body, headers=csrf(client))
    assert sent.status_code == 201, sent.text


def _income(client: TestClient, account_id: str, scope: str, amount: int) -> None:
    """Register one personal income line."""
    body = cash_body(account_id, amount)
    body["value_date"] = "2099-03-08"
    body["booking_date"] = "2099-03-08"
    body["txn_type"] = "transfer_in"
    body["description"] = "Rendimento teste"
    body["allocations"] = [_part(amount, scope, "receitas")]
    sent = client.post("/api/v1/transactions", json=body, headers=csrf(client))
    assert sent.status_code == 201, sent.text


def _part(amount: int, scope: str, category: str) -> dict[str, object]:
    """One allocation.

    Returns:
        The allocation.
    """
    return {
        "scope_code": scope,
        "category_code": category,
        "amount_minor": amount,
        "source": "manual",
    }


def _adult(client: TestClient, name: str, code: str) -> tuple[str, str]:
    """Create a member and a personal scope.

    Returns:
        The member id and the scope code.
    """
    member = client.post(
        "/api/v1/members",
        json={"display_name": name, "kind": "adult", "is_settlement_party": True},
        headers=csrf(client),
    )
    assert member.status_code == 201, member.text
    member_id = str(_object(member.text)["id"])
    scope = client.post(
        "/api/v1/scopes",
        json={
            "code": code,
            "label": {"pt-PT": "Pessoal", "en": "Personal"},
            "kind": "personal",
            "member_id": member_id,
        },
        headers=csrf(client),
    )
    assert scope.status_code == 201, scope.text
    return member_id, code


def _shares(client: TestClient, member_id: str, other: str) -> None:
    """Give two adults an even joint share on the report date."""
    joint = _joint_id()
    sent = client.put(
        f"/api/v1/scopes/{joint}/shares",
        json={
            "shares": [
                {"member_id": member_id, "share_bp": 5000, "valid_from": "2099-03-31"},
                {"member_id": other, "share_bp": 5000, "valid_from": "2099-03-31"},
            ]
        },
        headers=csrf(client),
    )
    assert sent.status_code == 200, sent.text


def _joint_id() -> str:
    """Return the seeded joint scope id.

    Returns:
        The id.
    """
    with database() as db:
        found = db.scalar(select(Scope.id).where(Scope.code == "joint"))
    assert found is not None
    return str(found)


def _get(
    client: TestClient,
    kind: str,
    mode: str,
    group: str,
    bounds: tuple[str, str] = (_FROM, _TO),
) -> str:
    """Read one report.

    Returns:
        The response text.
    """
    start, end = bounds
    sent = client.get(f"/api/v1/reports/{kind}?from={start}&to={end}&mode={mode}&group={group}")
    assert sent.status_code == 200, sent.text
    return str(sent.text)


def _member(client: TestClient, member_id: str, mode: str) -> str:
    """Read one member report.

    Returns:
        The response text.
    """
    path = f"/api/v1/reports/members/{member_id}?from={_FROM}&to={_TO}&mode={mode}"
    sent = client.get(path)
    assert sent.status_code == 200, sent.text
    return str(sent.text)


def _total(text: str) -> int:
    """Add the period totals.

    Returns:
        The minor units.
    """
    total = 0
    for period in _rows(text):
        amount = period.get("total_minor")
        assert isinstance(amount, int)
        total += amount
    return total


def _field(text: str, name: str) -> int:
    """Add one member field across periods.

    Returns:
        The minor units.
    """
    total = 0
    for period in _rows(text):
        amount = period.get(name)
        assert isinstance(amount, int)
        total += amount
    return total


def _pending(text: str) -> tuple[int, int]:
    """Read the pending figure.

    Returns:
        The count and the signed total.
    """
    body = json.loads(text)
    assert isinstance(body, dict)
    pending = body.get("pending")
    assert isinstance(pending, dict)
    count = pending.get("count")
    amount = pending.get("total_minor")
    assert isinstance(count, int)
    assert isinstance(amount, int)
    return count, amount


def _periods(text: str) -> tuple[str, ...]:
    """Return the period names.

    Returns:
        The names.
    """
    names: list[str] = []
    for period in _rows(text):
        names.append(str(period.get("period")))
    return tuple(names)


def _rows(text: str) -> tuple[dict[str, object], ...]:
    """Return the period objects.

    Returns:
        The periods.
    """
    body = json.loads(text)
    assert isinstance(body, dict)
    raw = body.get("periods")
    assert isinstance(raw, list)
    return tuple(item for item in raw if isinstance(item, dict))
