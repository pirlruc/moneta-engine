"""CSV export in both languages and dialects. Pending rows are left out."""

from fastapi.testclient import TestClient

from auth_support import csrf
from report_support import kept

_PATH = "/api/v1/exports/transactions.csv?from=2099-10-01&to=2099-10-31"


def test_both_dialects_round_trip_the_amount(account: tuple[TestClient, str]) -> None:
    """Portuguese Excel uses a semicolon and a comma. The other dialect uses a dot."""
    with kept(account) as (client, _username, _checking, cash):
        before_dot = str(client.get(f"{_PATH}&lang=pt-PT&dialect=rfc4180").text)
        before_comma = str(client.get(f"{_PATH}&lang=en&dialect=excel-pt").text)
        _lines(client, cash)
        dot = str(client.get(f"{_PATH}&lang=pt-PT&dialect=rfc4180").text)
        comma = str(client.get(f"{_PATH}&lang=en&dialect=excel-pt").text)
        assert dot.startswith("data_valor,")
        assert comma.startswith("value_date;")
        assert dot.count("-30.00") - before_dot.count("-30.00") == 1
        assert comma.count("-30,00") - before_comma.count("-30,00") == 1
        assert dot.count("Nota teste") - before_dot.count("Nota teste") == 1


def _lines(client: TestClient, cash: str) -> None:
    """One noted line and one line without a note."""
    _line(client, cash, -3000, "Nota teste")
    _line(client, cash, -3100, None)


def _line(client: TestClient, cash: str, amount: int, note: str | None) -> None:
    """Register one October line."""
    allocation: dict[str, object] = {
        "scope_code": "joint",
        "category_code": "varias",
        "amount_minor": amount,
        "source": "manual",
    }
    if note is not None:
        allocation["note"] = note
    sent = client.post(
        "/api/v1/transactions",
        json={
            "account_id": cash,
            "booking_date": "2099-10-02",
            "value_date": "2099-10-02",
            "description": "COMPRA LOJA CASA",
            "amount_minor": amount,
            "currency": "EUR",
            "txn_type": "purchase",
            "allocations": [allocation],
        },
        headers=csrf(client),
    )
    assert sent.status_code == 201, sent.text


def test_a_formula_in_a_note_is_exported_as_text(account: tuple[TestClient, str]) -> None:
    """The download marks a typed formula and leaves the amount a number."""
    with kept(account) as (client, _username, _checking, cash):
        _line(client, cash, -3200, "=1+1")
        dot = str(client.get(f"{_PATH}&lang=en&dialect=rfc4180").text)
        assert ",'=1+1" in dot
        assert ",=1+1" not in dot
        assert ",-32.00," in dot
