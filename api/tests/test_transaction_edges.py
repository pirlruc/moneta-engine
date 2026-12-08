"""Missing lines and unknown labels."""

from uuid import uuid4

from fastapi.testclient import TestClient

from import_support import _household
from ledger_support import call, code_of, part, put_parts, register


def test_a_missing_note_target_is_not_found(account: tuple[TestClient, str]) -> None:
    """A note edit of an unknown line is refused."""
    with _household(account) as (client, _name, _account):
        status, text = call(client, "PATCH", f"/api/v1/transactions/{uuid4()}", {"notes": "x"})
        assert status == 404
        assert code_of(text) == "not_found"


def test_a_missing_allocation_target_is_not_found(account: tuple[TestClient, str]) -> None:
    """Replacing parts of an unknown line is refused."""
    with _household(account) as (client, _name, _account):
        status, text = put_parts(client, str(uuid4()), [part(-1050)])
        assert status == 404
        assert code_of(text) == "not_found"


def test_unknown_labels_are_refused(account: tuple[TestClient, str]) -> None:
    """An unknown category, subcategory, or tag does not replace the parts."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        status, text = put_parts(client, txn_id, [{**part(-1050), "category_code": "nosuch"}])
        assert status == 422
        assert code_of(text) == "invalid_body"
        sub_status, sub_text = put_parts(
            client, txn_id, [{**part(-1050), "subcategory_code": "nosuch"}]
        )
        assert sub_status == 422
        assert code_of(sub_text) == "invalid_body"


def test_an_unknown_tag_is_refused(account: tuple[TestClient, str]) -> None:
    """An unknown tag does not replace the parts."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        status, text = put_parts(client, txn_id, [{**part(-1050), "tags": ["nosuch"]}])
        assert status == 422
        assert code_of(text) == "invalid_body"
