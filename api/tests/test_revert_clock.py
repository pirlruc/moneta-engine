"""A line that nobody touched is not an edited line, on the clock the service uses."""

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, update
from sqlalchemy.orm import Session as DbSession

from auth_support import database_url, settings_for
from import_support import _CSV, _household
from moneta.app import create_app
from moneta.auth.service import utc_now
from moneta.auth.throttle import LoginThrottle
from moneta.models import Txn
from staging_flow import _confirm, _pending, _post, _stage


def test_a_fresh_confirm_can_be_reverted(account: tuple[TestClient, str]) -> None:
    """Revert does not ask to be forced."""
    _, username = account
    app = create_app(settings_for(database_url()), throttle=LoginThrottle(utc_now), now=utc_now)
    with (
        TestClient(app, base_url="https://testserver") as client,
        _household((client, username)) as (_, _, account_id),
    ):
        batch_id = _stage(client, account_id, _CSV.encode())
        assert _confirm(client, _pending(client, batch_id)) == 200
        assert _post(client, f"/api/v1/imports/{batch_id}:revert", None) == 200


def test_a_line_of_the_first_release_can_be_reverted(account: tuple[TestClient, str]) -> None:
    """0.1.0 took both stamps from the database clock, a little after the confirmation."""
    with _household(account) as (client, _, account_id):
        batch_id = _stage(client, account_id, _CSV.encode())
        assert _confirm(client, _pending(client, batch_id)) == 200
        engine = create_engine(database_url())
        with DbSession(engine) as db:
            later = Txn.confirmed_at + timedelta(seconds=1)
            stmt = update(Txn).where(Txn.account_id == account_id)
            db.execute(stmt.values(created_at=later, updated_at=later))
            db.commit()
        engine.dispose()
        assert _post(client, f"/api/v1/imports/{batch_id}:revert", None) == 200
