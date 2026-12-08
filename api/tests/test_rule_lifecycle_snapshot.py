"""Edges of the rule list, the patch, and the taxonomy references."""

from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from moneta.models import Rule
from moneta.rules.document import _whole
from moneta.rules.revisions import _apply, _mapping
from rule_lifecycle_support import (
    _template,
)


def test_anonymous_mutations_are_refused(account: tuple[TestClient, str]) -> None:
    """A missing session is refused before a rule or a template changes."""
    client, _name = account
    read = client.get(f"/api/v1/rules/{uuid4()}")
    assert read.status_code == 401
    removed = client.delete(f"/api/v1/split-templates/{uuid4()}")
    assert removed.status_code == 401
    created = client.post("/api/v1/split-templates", json=_template("modelo ausente"))
    assert created.status_code == 401


def test_a_partial_snapshot_keeps_the_fields_it_can_read() -> None:
    """A revision snapshot that is missing or mistyped does not raise."""
    assert _whole(True) == 0
    assert _whole("no") == 0
    now = datetime(2024, 1, 2, tzinfo=UTC)
    user = uuid4()
    row = Rule(
        name="regra",
        description=None,
        priority=10,
        enabled=True,
        match={},
        action={},
        origin="manual",
        version=1,
        created_by=user,
        updated_by=user,
        created_at=now,
        updated_at=now,
    )
    _apply(row, {})
    _apply(row, _full_snapshot())
    _apply(row, _odd_snapshot())
    assert _mapping({"action": {1: "x"}}, "action") == {}
    assert _mapping({}, "match") is None


def _full_snapshot() -> dict[str, object]:
    """A snapshot with every field a restore reads."""
    return {
        "name": "regra nova",
        "description": "nota",
        "group_id": str(uuid4()),
        "priority": 40,
        "enabled": False,
        "match": {"all": []},
        "action": {"type": "tag", "tags": []},
        "origin": "manual",
        "archived_at": "2024-01-02T03:04:05",
    }


def _odd_snapshot() -> dict[str, object]:
    """A snapshot whose fields are the wrong types."""
    return {
        "name": 1,
        "origin": 1,
        "priority": "no",
        "enabled": "x",
        "match": [1],
        "action": [1],
        "archived_at": None,
    }
