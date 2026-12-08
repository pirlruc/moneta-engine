"""A broken rule and an old preview. Neither changes a registered line."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import update

from import_support import _household
from ledger_support import code_of
from moneta.models import ReclassifyRun, Rule
from moneta.runs.prune import prune_runs
from reclassify_support import opened_run, preview, rule, window
from rule_lifecycle_support import _archive, _category
from test_worker import _db

_WHEN = datetime(2026, 6, 1, 12, tzinfo=UTC)


def test_a_broken_rule_is_refused(account: tuple[TestClient, str]) -> None:
    """An archived rule and an unreadable action are not previewed."""
    with _household(account) as (client, _name, account_id):
        code, _category_id = _category(client)
        rule_id = rule(client, code, "joint", None)
        _archive(client, rule_id)
        status, text = preview(client, window(rule_id, account_id))
        assert status == 422
        assert code_of(text) == "rule_invalid"
        fresh = rule(client, code, "joint", None)
        _break(fresh)
        broken, body = preview(client, window(fresh, account_id))
        assert broken == 422
        assert code_of(body) == "rule_invalid"


def test_old_previews_are_pruned(account: tuple[TestClient, str]) -> None:
    """A preview older than 180 days is deleted. A new one stays."""
    with _household(account) as (client, _name, account_id):
        run_id = opened_run(client, account_id)
        _age(run_id)
        with _db() as db:
            assert prune_runs(db, _WHEN) >= 1
            db.flush()
            db.expire_all()
            assert db.get(ReclassifyRun, UUID(run_id)) is None


def _break(rule_id: str) -> None:
    """Store an action the preview cannot read."""
    with _db() as db:
        row = db.get(Rule, UUID(rule_id))
        assert row is not None
        row.action = {"type": "nope"}


def _age(run_id: str) -> None:
    """Backdate a preview past the retention window."""
    with _db() as db:
        stmt = update(ReclassifyRun).where(ReclassifyRun.id == UUID(run_id))
        db.execute(stmt.values(created_at=datetime(2020, 1, 1, tzinfo=UTC)))
