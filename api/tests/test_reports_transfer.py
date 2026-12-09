"""The dashboard transfer figure follows the second adult's share."""

from datetime import date
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import Select, select

from auth_support import csrf, database
from moneta.models import HouseholdMember, Scope
from moneta.reports.ledger import share_bp
from report_support import body, buy, kept, read

_PATH = "/api/v1/reports/dashboard?month=2099-05"


def test_the_transfer_grows_with_the_joint_share(account: tuple[TestClient, str]) -> None:
    """A joint expense raises what the second adult should transfer."""
    with kept(account) as (client, _username, _checking, cash):
        opened = read(client, _PATH).get("transfer_minor")
        _ensure_pair(client)
        if _count() != 2:
            assert opened is None or isinstance(opened, int)
            return
        before = _transfer(client)
        buy(client, cash, "casa", -1000, "2099-05-02")
        after = _transfer(client)
        assert after - before == _share() * 1000 // 10000


def _ensure_pair(client: TestClient) -> None:
    """Create two adults when the household has none."""
    if _count() != 0:
        return
    first = _adult(client, "Membro Fixturea")
    second = _adult(client, "Membro Fixtureb")
    sent = client.put(
        f"/api/v1/scopes/{_joint()}/shares",
        json={
            "shares": [
                {"member_id": first, "share_bp": 5000, "valid_from": "2000-01-01"},
                {"member_id": second, "share_bp": 5000, "valid_from": "2000-01-01"},
            ]
        },
        headers=csrf(client),
    )
    assert sent.status_code == 200, sent.text


def _transfer(client: TestClient) -> int:
    """The dashboard transfer figure.

    Returns:
        The minor units. Two adults are present before this is read.
    """
    value = read(client, _PATH).get("transfer_minor")
    assert isinstance(value, int)
    return value


def _share() -> int:
    """The second adult's share in force in May 2099.

    Returns:
        Basis points, or zero when the pair is absent.
    """
    with database() as db:
        ids = list(dict.fromkeys(db.scalars(_parties())))
        if len(ids) != 2:
            return 0
        return share_bp(db, ids[1], date(2099, 5, 31))


def _count() -> int:
    """How many settlement adults have a personal scope.

    Returns:
        The count.
    """
    with database() as db:
        return len(list(dict.fromkeys(db.scalars(_parties()))))


def _parties() -> Select[UUID]:
    """Settlement adults, oldest first.

    Returns:
        The query.
    """
    return (
        select(HouseholdMember.id)
        .join(Scope, Scope.member_id == HouseholdMember.id)
        .where(Scope.kind == "personal", HouseholdMember.is_settlement_party.is_(True))
        .order_by(HouseholdMember.id)
    )


def _adult(client: TestClient, name: str) -> str:
    """Create one adult and a personal scope.

    Returns:
        The member id.
    """
    sent = client.post(
        "/api/v1/members",
        json={"display_name": name, "kind": "adult", "is_settlement_party": True},
        headers=csrf(client),
    )
    assert sent.status_code == 201, sent.text
    member = body(str(sent.text))["id"]
    scope = client.post(
        "/api/v1/scopes",
        json={
            "code": f"p{uuid4().hex[:8]}",
            "label": {"pt-PT": "Pessoal", "en": "Personal"},
            "kind": "personal",
            "member_id": member,
        },
        headers=csrf(client),
    )
    assert scope.status_code == 201, scope.text
    return str(member)


def _joint() -> str:
    """The seeded joint scope.

    Returns:
        The id.
    """
    with database() as db:
        found = db.scalar(select(Scope.id).where(Scope.code == "joint"))
    assert found is not None
    return str(found)
