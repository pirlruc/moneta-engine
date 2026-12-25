"""What a retrain reads, and what a new version queues. The fit itself is replaced."""

from collections.abc import Iterator
from datetime import date
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from import_support import _household
from model_support import forget
from moneta.jobs import retrain as retraining
from moneta.models import ModelRun
from moneta_classify.features import Sample
from pipeline_support import Line, confirm, merchant, session, staged
from refresh_support import waiting
from worker_support import NOW, wipe_jobs


@pytest.fixture(autouse=True)
def fixture_clean() -> Iterator[None]:
    """Start and end with no jobs, no runs, and nothing fitted."""
    forget()
    yield
    forget()


@pytest.fixture(autouse=True)
def fixture_no_fit(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Replace the fit.

    Returns:
        The number of samples of each fit.
    """
    fits: list[int] = []

    def fitted(samples: list[Sample]) -> None:
        fits.append(len(samples))

    monkeypatch.setattr(retraining, "train_model", fitted)
    monkeypatch.setattr(retraining, "evaluate_samples", lambda _samples, _past, _scope: None)
    monkeypatch.setattr(retraining, "metrics_document", lambda _metrics: {"threshold": "0.9"})
    return fits


def test_only_the_newest_lines_train(
    account: tuple[TestClient, str],
    monkeypatch: pytest.MonkeyPatch,
    fixture_no_fit: list[int],
) -> None:
    """The cap keeps the newest lines. The older one is not read."""
    monkeypatch.setattr(retraining, "_NEWEST", 2, raising=False)
    with _household(account) as (client, _name, account_id):
        lines = [Line(date(2099, 1, day), f"COMPRA {merchant()}", -900) for day in (1, 2, 3)]
        for row in staged(client, account_id, lines):
            status, text = confirm(client, row)
            assert status == 200, text
        _train()

    assert fixture_no_fit == [2]


def test_a_new_version_queues_the_open_batches(account: tuple[TestClient, str]) -> None:
    """Open rows are scored again when another model becomes active, and only then."""
    with _household(account) as (client, _name, account_id):
        first = Line(date(2024, 4, 2), f"COMPRA {merchant()}", -900)
        (done,) = staged(client, account_id, [first])
        confirm(client, done)
        later = Line(date(2024, 4, 3), f"COMPRA {uuid4().hex} {merchant()}", -800)
        (row,) = staged(client, account_id, [later])
        wipe_jobs()
        _train()
        assert row["batch_id"] in [item["batch_id"] for item in waiting()]
        assert done["batch_id"] not in [item["batch_id"] for item in waiting()]
        wipe_jobs()
        _train()
        assert waiting() == []


def _train() -> None:
    """Retrain once, as the worker does."""
    with session() as db:
        retraining.retrain(db, NOW)
        db.commit()
        assert db.scalars(select(ModelRun.version).where(ModelRun.active.is_(True))).all()
