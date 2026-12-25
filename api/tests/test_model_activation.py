"""Changing the active model run never leaves two active rows, even for a moment."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import Session as DbSession

from auth_support import database_url
from moneta.jobs.retrain import _activate
from moneta.models import ModelRun

_FIRST = UUID("00000000-0000-4000-8000-000000000001")
_LAST = UUID("ffffffff-ffff-4fff-bfff-ffffffffffff")


def test_an_older_run_can_become_active_again() -> None:
    """The flush order follows the id, so the old flag has to be cleared first."""
    engine = create_engine(database_url())
    with DbSession(engine) as db:
        older = _run(_FIRST, "activation-older", False)
        db.add_all([older, _run(_LAST, "activation-newer", True)])
        db.commit()
        _activate(db, older)
        db.commit()
        active = list(db.scalars(select(ModelRun.version).where(ModelRun.active.is_(True))))
        db.execute(delete(ModelRun).where(ModelRun.id.in_([_FIRST, _LAST])))
        db.commit()
    engine.dispose()
    assert active == ["activation-older"]


def _run(run_id: UUID, version: str, active: bool) -> ModelRun:
    """One stored run."""
    return ModelRun(
        id=run_id,
        version=version,
        trained_at=datetime(2026, 1, 1, tzinfo=UTC),
        n_samples=1,
        metrics={},
        thresholds={},
        active=active,
    )
