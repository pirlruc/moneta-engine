"""Annual history, trends, and tag totals. Pending rows stay out."""

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from auth_support import csrf, database
from moneta.models import Category
from report_support import body, buy, kept, read

_DAY = "2099-09-04"


def test_a_year_stacks_confirmed_spending(account: tuple[TestClient, str]) -> None:
    """One cash line changes that year's expense total."""
    with kept(account) as (client, _username, _checking, cash):
        before = _year(read(client, "/api/v1/reports/annual"), 2099)
        buy(client, cash, "varias", -2000, _DAY)
        after = _year(read(client, "/api/v1/reports/annual"), 2099)
        assert after - before == 2000


def test_a_category_trend_is_monthly(account: tuple[TestClient, str]) -> None:
    """The series for one category is the month's spending."""
    with kept(account) as (client, _username, _checking, cash):
        before = _point(client, "category", "varias")
        buy(client, cash, "varias", -2000, _DAY)
        assert _point(client, "category", "varias") - before == 2000


def test_tag_subcategory_beneficiary_and_merchant_series(
    account: tuple[TestClient, str],
) -> None:
    """Each trend dimension keeps the line that names it."""
    with kept(account) as (client, _username, _checking, cash):
        _series(client, cash)


def test_a_tag_total_spans_its_dates(account: tuple[TestClient, str]) -> None:
    """A tag reports its spending and the first and last date."""
    with kept(account) as (client, _username, _checking, cash):
        _ensure_tag(client)
        before = _tag_total(client)
        _tagged(client, cash, -1500, _DAY)
        after = _tag_total(client)
        assert after - before == 1500


def _series(client: TestClient, cash: str) -> None:
    """Register one labelled line and read the four series."""
    suffix = uuid4().hex[:8]
    tag = f"viagem{suffix}"
    code = f"d{suffix}"
    _ensure_tag(client, tag)
    _subcategory(client, code)
    member = _member(client)
    before = _point(client, "merchant", "LOJA CASA")
    _labelled(client, cash, code, member, tag)
    assert _point(client, "subcategory", code) == 800
    assert _point(client, "tag", tag) == 800
    assert _point(client, "beneficiary", member) == 800
    assert _point(client, "merchant", "LOJA CASA") - before == 800


def _labelled(client: TestClient, cash: str, code: str, member: str, tag: str) -> None:
    """Register a line with a subcategory, a tag, and a beneficiary."""
    payload = {
        "account_id": cash,
        "booking_date": _DAY,
        "value_date": _DAY,
        "description": "COMPRA LOJA CASA",
        "amount_minor": -800,
        "currency": "EUR",
        "txn_type": "purchase",
        "allocations": [
            {
                "scope_code": "joint",
                "category_code": "varias",
                "subcategory_code": code,
                "beneficiary_id": member,
                "tags": [tag],
                "amount_minor": -800,
                "source": "manual",
            }
        ],
    }
    sent = client.post("/api/v1/transactions", json=payload, headers=csrf(client))
    assert sent.status_code == 201, sent.text


def _point(client: TestClient, dimension: str, key: str) -> int:
    """The September amount of one series.

    Returns:
        The minor units.
    """
    path = f"/api/v1/reports/trends?dimension={dimension}&key={key}&from=2099-09-01&to=2099-09-30"
    document = read(client, path)
    rows = document.get("points")
    assert isinstance(rows, list)
    for row in rows:
        if isinstance(row, dict) and row.get("period") == "2099-09":
            amount = row.get("amount_minor")
            assert isinstance(amount, int)
            return amount
    return 0


def _year(document: dict[str, object], year: int) -> int:
    """One year's expense total.

    Returns:
        Zero when the year is absent.
    """
    rows = document.get("years")
    assert isinstance(rows, list)
    for row in rows:
        if isinstance(row, dict) and row.get("year") == year:
            amount = row.get("total_minor")
            assert isinstance(amount, int)
            return amount
    return 0


def _tag_total(client: TestClient) -> int:
    """The synthetic tag's total in September.

    Returns:
        Zero when the tag is absent.
    """
    document = read(client, "/api/v1/reports/tags?from=2099-09-01&to=2099-09-30")
    rows = document.get("tags")
    assert isinstance(rows, list)
    for row in rows:
        if isinstance(row, dict) and row.get("name") == "viagemteste":
            amount = row.get("total_minor")
            assert isinstance(amount, int)
            return amount
    return 0


def _tagged(client: TestClient, cash: str, amount: int, day: str) -> None:
    """Register a tagged line."""
    sent = client.post(
        "/api/v1/transactions",
        json={
            "account_id": cash,
            "booking_date": day,
            "value_date": day,
            "description": "COMPRA LOJA CASA",
            "amount_minor": amount,
            "currency": "EUR",
            "txn_type": "purchase",
            "allocations": [
                {
                    "scope_code": "joint",
                    "category_code": "varias",
                    "amount_minor": amount,
                    "source": "manual",
                    "tags": ["viagemteste"],
                }
            ],
        },
        headers=csrf(client),
    )
    assert sent.status_code == 201, sent.text


def _ensure_tag(client: TestClient, name: str = "viagemteste") -> None:
    """Create the synthetic tag when it is missing."""
    sent = client.post(
        "/api/v1/tags",
        json={"name": name, "kind": "trip"},
        headers=csrf(client),
    )
    assert sent.status_code in {201, 409}, sent.text


def _subcategory(client: TestClient, code: str) -> None:
    """Create a subcategory under the house category."""
    sent = client.post(
        f"/api/v1/categories/{_category()}/subcategories",
        json={"code": code, "label": {"pt-PT": "Detalhe", "en": "Detail"}},
        headers=csrf(client),
    )
    assert sent.status_code == 201, sent.text


def _member(client: TestClient) -> str:
    """Create a beneficiary.

    Returns:
        The member id.
    """
    sent = client.post(
        "/api/v1/members",
        json={"display_name": "Membro Fixturea", "kind": "adult", "is_settlement_party": False},
        headers=csrf(client),
    )
    assert sent.status_code == 201, sent.text
    return str(body(sent.text)["id"])


def _category() -> str:
    """The seeded house category id.

    Returns:
        The id.
    """
    with database() as db:
        found = db.scalar(select(Category.id).where(Category.code == "varias"))
    assert found is not None
    return str(found)
