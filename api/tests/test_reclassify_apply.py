"""Applying and reverting a preview. A job writes the accepted lines."""

from uuid import uuid4

from fastapi.testclient import TestClient

from auth_support import csrf
from import_support import _household, _object
from ledger_support import code_of, part, put_parts, register
from reclassify_support import accept, label, perform, preview, rule, scope_of, window
from rule_lifecycle_support import _category, _sub


def test_a_preview_applies_and_reverts(account: tuple[TestClient, str]) -> None:
    """Accepting a label change writes it, and revert puts the line back."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        before = label(txn_id)
        code, category_id = _category(client)
        sub, _sub_id = _sub(client, category_id, f"s{uuid4().hex[:8]}")
        opened = _open(client, account_id, code, sub, scope_of(txn_id))
        status, text = accept(client, opened[0], opened[1], {"accept_label_changes": True})
        assert status == 202, text
        perform(opened[0])
        assert label(txn_id) == code
        perform(opened[0])
        sent = client.post(f"/api/v1/reclassify-runs/{opened[0]}:revert", headers=csrf(client))
        assert sent.status_code == 200, sent.text
        assert '"reverted":1' in sent.text.replace(" ", "")
        assert label(txn_id) == before


def test_a_second_apply_is_a_no_op(account: tuple[TestClient, str]) -> None:
    """Applying again after the job finishes does not queue another write."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        code, _category_id = _category(client)
        opened = _open(client, account_id, code, None, scope_of(txn_id))
        status, text = accept(client, opened[0], opened[1], {"accept_label_changes": True})
        assert status == 202, text
        again, retry = accept(client, opened[0], opened[1], {"accept_label_changes": True})
        assert again == 202, retry
        assert _object(text)["job_id"] == _object(retry)["job_id"]
        perform(opened[0])
        done, body = accept(client, opened[0], opened[1], {"accept_label_changes": True})
        assert done == 200, body
        assert '"written":0' in body.replace(" ", "")


def test_declining_labels_writes_nothing(account: tuple[TestClient, str]) -> None:
    """A label change stays put until it is accepted."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        before = label(txn_id)
        code, _category_id = _category(client)
        opened = _open(client, account_id, code, None)
        status, text = accept(client, opened[0], opened[1], {"accept_label_changes": False})
        assert status == 200, text
        assert '"written":0' in text.replace(" ", "")
        assert label(txn_id) == before


def test_an_edit_stales_the_preview(account: tuple[TestClient, str]) -> None:
    """A line edited after the preview cannot be applied."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        code, _category_id = _category(client)
        opened = _open(client, account_id, code, None)
        piece = part(-1050)
        piece["scope_code"] = scope_of(txn_id)
        replaced, _text = put_parts(client, txn_id, [piece])
        assert replaced == 200
        status, text = accept(client, opened[0], opened[1], {"accept_label_changes": True})
        assert status == 409
        assert code_of(text) == "preview_stale"


def test_a_new_rule_stales_the_preview(account: tuple[TestClient, str]) -> None:
    """Saving a rule after the preview makes the preview stale."""
    with _household(account) as (client, _name, account_id):
        register(client, account_id)
        code, _category_id = _category(client)
        opened = _open(client, account_id, code, None)
        rule(client, code, "joint", None)
        status, text = accept(client, opened[0], opened[1], {"accept_label_changes": True})
        assert status == 409
        assert code_of(text) == "preview_stale"
        sent = client.post(
            f"/api/v1/reclassify-runs/{opened[0]}:apply",
            json={"accept_label_changes": True},
            headers=csrf(client),
        )
        assert sent.status_code == 409


def test_an_edit_after_apply_is_left_alone(account: tuple[TestClient, str]) -> None:
    """Revert does not overwrite a line that changed after the apply."""
    with _household(account) as (client, _name, account_id):
        txn_id = register(client, account_id)
        code, _category_id = _category(client)
        opened = _open(client, account_id, code, None, scope_of(txn_id))
        status, text = accept(client, opened[0], opened[1], {"accept_label_changes": True})
        assert status == 202, text
        perform(opened[0])
        piece = part(-1050)
        piece["scope_code"] = scope_of(txn_id)
        replaced, _text = put_parts(client, txn_id, [piece])
        assert replaced == 200, _text
        sent = client.post(f"/api/v1/reclassify-runs/{opened[0]}:revert", headers=csrf(client))
        assert sent.status_code == 200, sent.text
        assert '"skipped_modified":1' in sent.text.replace(" ", "")


def test_apply_needs_the_preview_hash(account: tuple[TestClient, str]) -> None:
    """If-Match carries the preview hash."""
    with _household(account) as (client, _name, account_id):
        register(client, account_id)
        code, _category_id = _category(client)
        opened = _open(client, account_id, code, None)
        sent = client.post(
            f"/api/v1/reclassify-runs/{opened[0]}:apply",
            json={"accept_label_changes": True},
            headers=csrf(client),
        )
        assert sent.status_code == 428
        wrong, text = accept(client, opened[0], "0" * 64, {"accept_label_changes": True})
        assert wrong == 409
        assert code_of(text) == "preview_stale"


def _open(
    client: TestClient,
    account_id: str,
    code: str,
    sub: str | None,
    scope: str = "joint",
) -> tuple[str, str]:
    """Preview one rule.

    Returns:
        The run id and the hash.
    """
    rule_id = rule(client, code, scope, sub)
    status, text = preview(client, window(rule_id, account_id))
    assert status == 201, text
    found = _object(text)
    return str(found["id"]), str(found["result_hash"])
