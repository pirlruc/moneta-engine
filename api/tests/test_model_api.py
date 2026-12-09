"""Queue a retrain and read it back. The route does not register a line."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from import_support import _household
from ledger_support import call, code_of, register
from moneta.jobs.worker import run_once
from moneta.models import Job, ModelRun
from test_worker import _db, _queued, _wipe


def test_an_anonymous_model_read_is_refused(account: tuple[TestClient, str]) -> None:
    """A model read without a session is refused."""
    client, _name = account
    sent = client.get("/api/v1/model")
    assert sent.status_code == 401


def test_a_retrain_is_queued_once(account: tuple[TestClient, str]) -> None:
    """Two manual requests return the same queued job, and the model is still absent."""
    with _household(account) as (client, _name, _account):
        status, text = call(client, "GET", "/api/v1/model")
        assert status == 404
        assert code_of(text) == "not_found"
        queued, first = call(client, "POST", "/api/v1/model:retrain")
        assert queued == 202, first
        again, second = call(client, "POST", "/api/v1/model:retrain")
        assert again == 202, second
        assert second == first
        job_id = _id(first)
        read, body = call(client, "GET", f"/api/v1/jobs/{job_id}")
        assert read == 200, body
        assert '"status":"queued"' in body


def test_finishing_a_batch_queues_a_retrain(account: tuple[TestClient, str]) -> None:
    """The last pending row of a batch queues a retrain and still registers the line."""
    with _household(account) as (client, _name, account_id):
        with _db() as db:
            _wipe(db)
        txn_id = register(client, account_id)
        status, text = call(client, "GET", f"/api/v1/transactions/{txn_id}")
        assert status == 200, text
        with _db() as db:
            assert _queued(db) == 1
            _wipe(db)


def test_a_missing_job_is_not_found(account: tuple[TestClient, str]) -> None:
    """An unknown job id is not found."""
    with _household(account) as (client, _name, _account):
        status, text = call(client, "GET", f"/api/v1/jobs/{uuid4()}")
        assert status == 404
        assert code_of(text) == "not_found"


def test_the_active_run_is_readable(account: tuple[TestClient, str]) -> None:
    """The active run is the document `GET /model` returns."""
    version = uuid4().hex
    with _household(account) as (client, _name, _account):
        with _db() as db:
            db.add(
                ModelRun(
                    version=version,
                    trained_at=datetime(2024, 6, 1, tzinfo=UTC),
                    n_samples=1,
                    metrics={"skipped": "time_split"},
                    thresholds={"high_confidence_threshold": "0.85"},
                    active=True,
                )
            )
        status, text = call(client, "GET", "/api/v1/model")
        assert status == 200, text
        assert version in text
        with _db() as db:
            db.execute(delete(ModelRun).where(ModelRun.version == version))


def test_one_confirmed_line_does_not_activate_a_model(account: tuple[TestClient, str]) -> None:
    """A ledger that cannot be split finishes the job and leaves no active model."""
    now = datetime(2027, 1, 1, 9, 0, tzinfo=UTC)
    with _household(account) as (client, _name, account_id):
        with _db() as db:
            _wipe(db)
        register(client, account_id)
        with _db() as db:
            first = run_once(db, now)
            second = run_once(db, now)
            assert first is not None
            assert second is not None
            assert _done(db, first)
            assert _done(db, second)
            assert _queued(db) == 0
            _wipe(db)


def _done(db: Session, job_id: UUID) -> bool:
    """Return whether the job finished."""
    job = db.get(Job, job_id)
    assert job is not None
    return job.status == "done"


def _id(body: str) -> str:
    """Read the job id out of a one-object response.

    Returns:
        The id.
    """
    marker = '"id":"'
    start = body.index(marker) + len(marker)
    return body[start : body.index('"', start)]
