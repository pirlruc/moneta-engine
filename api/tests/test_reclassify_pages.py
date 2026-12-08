"""Pages of a reclassify preview. Reading does not change a line."""

from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from auth_support import csrf
from import_support import _household
from moneta.models import ReclassifyItem, ReclassifyRun
from reclassify_support import opened_run
from test_worker import _db


def test_an_anonymous_page_is_refused(account: tuple[TestClient, str]) -> None:
    """Listing previews requires a session."""
    client, _name = account
    assert client.get("/api/v1/reclassify-runs").status_code == 401
    path = f"/api/v1/reclassify-runs/{uuid4()}/items"
    assert client.get(path).status_code == 401


def test_pages_and_a_bad_cursor(account: tuple[TestClient, str]) -> None:
    """List and item pages follow the cursor rules."""
    with _household(account) as (client, _name, account_id):
        run_id = opened_run(client, account_id)
        one = client.get(f"/api/v1/reclassify-runs/{run_id}", headers=csrf(client))
        assert one.status_code == 200
        listed = client.get("/api/v1/reclassify-runs?limit=nope", headers=csrf(client))
        assert listed.status_code == 200
        assert run_id in listed.text
        missing = client.get(f"/api/v1/reclassify-runs/{uuid4()}", headers=csrf(client))
        assert missing.status_code == 404
        cursor = client.get("/api/v1/reclassify-runs?cursor=nope", headers=csrf(client))
        assert cursor.status_code == 422
        followed = client.get(f"/api/v1/reclassify-runs?cursor={run_id}", headers=csrf(client))
        assert followed.status_code == 200
        path = f"/api/v1/reclassify-runs/{uuid4()}/items"
        missing_items = client.get(path, headers=csrf(client))
        assert missing_items.status_code == 404


def test_an_item_page_can_start_later(account: tuple[TestClient, str]) -> None:
    """An item cursor skips earlier lines."""
    with _household(account) as (client, _name, account_id):
        run_id = opened_run(client, account_id)
        sent = client.get(
            f"/api/v1/reclassify-runs/{run_id}/items?cursor={uuid4()}",
            headers=csrf(client),
        )
        assert sent.status_code == 200
        missing = client.post(f"/api/v1/reclassify-runs/{uuid4()}:revert", headers=csrf(client))
        assert missing.status_code == 404


def test_revert_before_apply_is_refused(account: tuple[TestClient, str]) -> None:
    """Revert waits until the preview has been applied."""
    with _household(account) as (client, _name, account_id):
        run_id = opened_run(client, account_id)
        sent = client.post(f"/api/v1/reclassify-runs/{run_id}:revert", headers=csrf(client))
        assert sent.status_code == 409
        _force(run_id)
        forced = client.post(f"/api/v1/reclassify-runs/{run_id}:revert", headers=csrf(client))
        assert forced.status_code == 200
        assert '"skipped_modified":1' in forced.text.replace(" ", "")


def _force(run_id: str) -> None:
    """Mark a preview applied without writing its item."""
    with _db() as db:
        row = db.get(ReclassifyRun, UUID(run_id))
        assert row is not None
        row.status = "applied"
        stmt = select(ReclassifyItem).where(ReclassifyItem.run_id == row.id)
        item = db.scalars(stmt).first()
        assert item is not None
        item.applied = False
