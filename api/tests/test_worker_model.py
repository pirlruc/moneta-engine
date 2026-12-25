"""The model version follows the labels, and a version that failed is not fitted again."""

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from auth_support import database
from import_support import _household
from ledger_support import register
from moneta.jobs import retrain as retraining
from moneta.jobs.memory import reset_memory
from moneta.jobs.worker import run_once
from moneta.models import Allocation, Category, ModelRun
from moneta_classify.evaluate import RunMetrics, evaluate_samples
from moneta_classify.features import Sample
from worker_support import wipe_jobs

_NOW = datetime(2024, 9, 1, 12, tzinfo=UTC)


@pytest.fixture(autouse=True)
def fixture_clean() -> Iterator[None]:
    """No jobs, no runs, and nothing fitted."""
    _clear()
    yield
    _clear()


def test_a_relabelled_line_is_a_new_version(account: tuple[TestClient, str]) -> None:
    """The same parts with another category train another model."""
    with _household(account) as (client, _name, account_id):
        register(client, account_id)
        first = _train()
        with database() as db:
            used = db.scalars(select(Allocation.category_id)).one()
            other = db.scalars(select(Category.id).where(Category.id != used)).first()
            db.execute(update(Allocation).values(category_id=other))
        second = _train()

    assert len(first) == 1
    assert len(second) == 2
    wipe_jobs()


def test_a_version_that_failed_is_not_fitted_again(
    account: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """One ledger that cannot be split is tried once, and no poll fits it."""
    fits: list[int] = []
    real = evaluate_samples

    def counted(samples: list[Sample], past: tuple[()], scope: str) -> RunMetrics:
        fits.append(len(samples))
        return real(samples, past, scope)

    monkeypatch.setattr(retraining, "evaluate_samples", counted)
    with _household(account) as (client, _name, account_id):
        register(client, account_id)
        with database() as db:
            db.add(_active("v-unbuildable"))
        wipe_jobs()
        with database() as db:
            run_once(db, _NOW)
            run_once(db, _NOW)
        polled = len(fits)
        _train()
        _train()

    assert polled == 0
    assert len(fits) == 1
    wipe_jobs()


def test_a_fitted_version_is_kept_and_a_rolled_back_one_is_fitted_again(
    account: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A held model is only made active. When its run is gone it is fitted and stored again."""
    fits: list[int] = []

    def fitted(samples: list[Sample]) -> None:
        fits.append(len(samples))

    monkeypatch.setattr(retraining, "train_model", fitted)
    monkeypatch.setattr(retraining, "evaluate_samples", lambda _samples, _past, _scope: None)
    monkeypatch.setattr(retraining, "metrics_document", lambda _metrics: {"threshold": "0.9"})
    with _household(account) as (client, _name, account_id):
        register(client, account_id)
        first = _train()
        with database() as db:
            db.execute(update(ModelRun).values(active=False))
        _train()
        with database() as db:
            assert db.scalars(select(ModelRun.active)).all() == [True]
            db.execute(delete(ModelRun))
        again = _train()

    assert again == first
    assert len(fits) == 2


def _train() -> list[str]:
    """Fit once from the ledger.

    Returns:
        The stored versions.
    """
    with database() as db:
        retraining.retrain(db, _NOW)
        db.commit()
        return list(db.scalars(select(ModelRun.version)))


def _active(version: str) -> ModelRun:
    """An active run that this process cannot rebuild."""
    return ModelRun(
        version=version,
        trained_at=_NOW,
        n_samples=1,
        metrics={},
        thresholds={},
        active=True,
    )


def _clear() -> None:
    """Forget every job, run, and fitted model."""
    wipe_jobs()
    reset_memory()
    with database() as db:
        db.execute(delete(ModelRun))
