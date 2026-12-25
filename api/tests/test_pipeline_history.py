"""History reaches an import, and a guess is shown with the right certainty."""

from datetime import date, timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete

from import_support import _household
from moneta.models import ModelRun
from pipeline_support import (
    Line,
    confirmed,
    merchant,
    parts,
    personal_scope,
    proposal,
    session,
    staged,
)

_START = date(2024, 3, 1)


def test_confirmed_lines_of_a_merchant_vote(account: tuple[TestClient, str]) -> None:
    """History: three confirmed lines propose their label."""
    shop = merchant()
    with _household(account) as (client, _name, account_id):
        confirmed(client, account_id, shop, 3, category="casa")
        (row,) = staged(client, account_id, [Line(date(2024, 4, 1), f"COMPRA {shop}", -700)])
        assert proposal(row)["source"] == "history"
        assert parts(row)[0]["category_code"] == "casa"


def test_staged_lines_never_vote(account: tuple[TestClient, str]) -> None:
    """The same merchant staged five times without a confirmation gives no history."""
    shop = merchant()
    with _household(account) as (client, _name, account_id):
        for week in range(5):
            day = _START + timedelta(weeks=week)
            (row,) = staged(client, account_id, [Line(day, f"COMPRA {shop}", -700)])
        assert proposal(row)["source"] == "fallback"


def test_a_guess_about_another_person_is_not_certain(account: tuple[TestClient, str]) -> None:
    """History that names a personal scope of someone else is capped at medium."""
    shop = merchant()
    with _household(account) as (client, _name, account_id):
        scope = personal_scope(client)
        confirmed(client, account_id, shop, 10, scope=scope)
        (row,) = staged(client, account_id, [Line(date(2024, 6, 1), f"COMPRA {shop}", -700)])
        assert proposal(row)["source"] == "history"
        assert parts(row)[0]["scope_code"] == scope
        assert row["confidence_band"] == "medium"


def test_the_threshold_of_the_active_model_is_used(account: tuple[TestClient, str]) -> None:
    """A model that asks for more confidence moves a proposal out of the high band."""
    shop = merchant()
    with _household(account) as (client, _name, account_id):
        confirmed(client, account_id, shop, 9, category="casa")
        (usual,) = staged(client, account_id, [Line(date(2024, 6, 1), f"COMPRA {shop}", -700)])
        run = _strict_model()
        try:
            (strict,) = staged(client, account_id, [Line(date(2024, 6, 2), f"COMPRA {shop}", -700)])
        finally:
            _forget_model(run)
        assert usual["confidence_band"] == "high"
        assert strict["confidence_band"] == "medium"


def _strict_model() -> UUID:
    """Make a run active that asks for 0.95."""
    with session() as db:
        run = ModelRun(
            version=uuid4().hex,
            trained_at=date(2024, 1, 1),
            n_samples=1,
            metrics={},
            thresholds={"high_confidence_threshold": "0.950"},
            active=True,
        )
        db.add(run)
        db.commit()
        return run.id


def _forget_model(run_id: UUID) -> None:
    """Remove that run."""
    with session() as db:
        db.execute(delete(ModelRun).where(ModelRun.id == run_id))
        db.commit()
