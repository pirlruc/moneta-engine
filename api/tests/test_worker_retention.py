"""The night deletes what has aged out, and a long apply checks its claim."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, text, update
from sqlalchemy.orm import Session, make_transient

from auth_support import database
from import_support import _household
from ledger_support import register
from moneta.jobs import sessions as purging
from moneta.jobs.lease import LeaseLost, hold
from moneta.jobs.nightly import run_nightly
from moneta.jobs.queue import dedupe_key, enqueue, push_back
from moneta.jobs.worker import run_once
from moneta.models import Allocation, AppUser, Job, ReclassifyItem, Rule, RuleStat, Txn
from moneta.models.identity import Session as SessionRow
from moneta.runs import perform as performing
from reclassify_support import accept, rule, scope_of
from rule_lifecycle_support import _category
from test_reclassify_apply import _open
from worker_support import wipe_jobs

_NOW = datetime(2031, 3, 1, 4, tzinfo=UTC)


@pytest.fixture(autouse=True)
def fixture_clean() -> Iterator[None]:
    """No jobs and no night recorded."""
    wipe_jobs()
    yield
    wipe_jobs()


def test_the_night_deletes_old_sessions_and_jobs(
    account: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sessions go a day after they end, done jobs after 30 days, dead ones after 180."""
    monkeypatch.setattr(purging, "_CHUNK", 1)
    _client, username = account
    with database() as db:
        user = db.scalars(select(AppUser).where(AppUser.username == username)).one()
        for name, ago in (("old-a", 2), ("old-b", 3), ("recent", 0.5)):
            db.add(_session(name, user.id, _NOW - timedelta(days=ago)))
        user_id = user.id
        kept = [_job(db, "done", 29), _job(db, "dead", 179), _job(db, "queued", 400)]
        _job(db, "done", 31)
        _job(db, "dead", 181)

    with database() as db:
        assert run_nightly(db, _NOW)
        assert not run_nightly(db, _NOW)
    with database() as db:
        left = set(db.scalars(select(SessionRow.token_hash)))
        jobs = set(db.scalars(select(Job.id).where(Job.kind == "parse_import")))
        db.execute(delete(SessionRow).where(SessionRow.user_id == user_id))

    assert b"recent" in left
    assert not {b"old-a", b"old-b"} & left
    assert jobs == set(kept)


def test_the_night_counts_the_recent_lines_of_a_rule(account: tuple[TestClient, str]) -> None:
    """Only lines confirmed in the last 30 days are hits."""
    with _household(account) as (client, _name, account_id):
        txn_id = UUID(register(client, account_id))
        code, _category_id = _category(client)
        rule_id = UUID(rule(client, code, "joint", None))
        with database() as db:
            db.execute(update(Allocation).values(rule_id=rule_id, rule_version=1))
            db.execute(update(Txn).where(Txn.id == txn_id).values(confirmed_at=_NOW))
        with database() as db:
            run_nightly(db, _NOW)
        with database() as db:
            recent = db.get(RuleStat, rule_id)
            assert recent is not None and recent.hits_30d == 1
        wipe_jobs()
        with database() as db:
            run_nightly(db, _NOW + timedelta(days=31))
        with database() as db:
            later = db.get(RuleStat, rule_id)
            assert later is not None and later.hits_30d == 0
            db.execute(update(Allocation).values(rule_id=None, rule_version=None))
        assert db.scalar(select(Rule.id).where(Rule.id == rule_id)) is not None


def test_an_apply_writes_in_parts_while_it_holds_the_claim(
    account: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first part stays when the claim is taken before the second."""
    monkeypatch.setattr(performing, "_CHUNK", 1)
    with _household(account) as (client, _name, account_id):
        run_id = _two_line_run(client, account_id)
        thief = uuid4()
        real = hold
        parts: list[int] = []

        def second_part_is_lost(db: Session, job: Job) -> None:
            parts.append(1)
            if len(parts) == 2:
                with database() as other:
                    other.execute(text("SET lock_timeout = '2s'"))
                    other.execute(update(Job).where(Job.id == job.id).values(claim_token=thief))
            real(db, job)

        monkeypatch.setattr(performing, "hold", second_part_is_lost)
        with database() as db:
            job_id = run_once(db, datetime(2031, 1, 1, tzinfo=UTC))
        with database() as db:
            job = db.get(Job, job_id)
            assert job is not None
            assert (job.status, job.claim_token) == ("running", thief)
            applied = db.scalars(
                select(ReclassifyItem.applied).where(ReclassifyItem.run_id == run_id)
            ).all()
            assert sorted(applied) == [False, True]
            db.execute(delete(ReclassifyItem).where(ReclassifyItem.run_id == run_id))


def test_a_claim_is_checked_only_for_a_claimed_job() -> None:
    """A job that was never claimed has no token. A stale one is refused."""
    with database() as db:
        hold(db, Job(id=uuid4()))
        with pytest.raises(LeaseLost):
            hold(db, Job(id=uuid4(), claim_token=uuid4()))


def test_each_request_has_its_key() -> None:
    """The same work is one key. Another night, batch, or choice of lines is another."""
    night: dict[str, object] = {"reason": "nightly", "day": "2031-03-01"}
    assert dedupe_key("lint_rules", night) == "nightly:2031-03-01:lint_rules"
    assert dedupe_key("lint_rules", {"ruleset_version": 4}) == "lint_rules"
    assert dedupe_key("retrain_model", {"reason": "manual"}) == "retrain_model:manual"
    assert dedupe_key("retrain_model", {"source": "legacy"}) == "retrain_model"
    batch: dict[str, object] = {"batch_id": "b1", "ruleset_version": 2}
    assert dedupe_key("reclassify_staging", batch) == "reclassify_staging:b1"
    first: dict[str, object] = {"run_id": "r1", "txn_ids": "a"}
    second: dict[str, object] = {"run_id": "r1", "txn_ids": "b"}
    assert dedupe_key("apply_reclassify_run", first) != dedupe_key("apply_reclassify_run", second)


def test_a_debounce_only_moves_a_job_later() -> None:
    """An earlier time changes nothing, and a missing job is reported."""
    payload: dict[str, object] = {"reason": "confirmations"}
    with database() as db:
        assert not push_back(db, "retrain_model", payload, _NOW)
        job = enqueue(db, "retrain_model", payload, _NOW)
        assert push_back(db, "retrain_model", payload, _NOW - timedelta(hours=1))
        db.refresh(job)
        assert job.run_after == _NOW
        again = enqueue(db, "retrain_model", payload, _NOW + timedelta(hours=1), later=True)
        assert again.id == job.id
        assert again.run_after == _NOW + timedelta(hours=1)


def _two_line_run(client: TestClient, account_id: str) -> UUID:
    """Queue the apply of a preview that holds two lines.

    Returns:
        The run id.
    """
    txn_id = UUID(register(client, account_id))
    code, _category_id = _category(client)
    opened = _open(client, account_id, code, None, scope_of(str(txn_id)))
    status, body = accept(client, opened[0], opened[1], {"accept_label_changes": True})
    assert status == 202, body
    run_id = UUID(opened[0])
    with database() as db:
        copy = _copy_line(db, txn_id)
        item = db.get(ReclassifyItem, (run_id, txn_id))
        assert item is not None
        db.add(ReclassifyItem(run_id=run_id, txn_id=copy, before=item.before, after=item.after))
        job = db.scalars(select(Job).where(Job.kind == "apply_reclassify_run")).one()
        chosen: dict[str, object] = {"txn_ids": f"{txn_id},{copy}"}
        job.payload = job.payload | chosen
        job.run_after = datetime(2030, 1, 1, tzinfo=UTC)
        db.execute(delete(Job).where(Job.kind != "apply_reclassify_run"))
    return run_id


def _copy_line(db: Session, txn_id: UUID) -> UUID:
    """Register the same line a second time.

    Returns:
        The new id.
    """
    parts = db.scalars(select(Allocation).where(Allocation.txn_id == txn_id)).all()
    line = db.get(Txn, txn_id)
    assert line is not None
    db.expunge(line)
    make_transient(line)
    copy = uuid4()
    line.id = copy
    line.occurrence += 1
    db.add(line)
    db.flush()
    for part in parts:
        db.add(
            Allocation(
                txn_id=copy,
                position=part.position,
                amount_minor=part.amount_minor,
                scope_id=part.scope_id,
                category_id=part.category_id,
                subcategory_id=part.subcategory_id,
                source=part.source,
            )
        )
    db.flush()
    return copy


def _session(name: str, user_id: UUID, expires: datetime) -> SessionRow:
    """One stored session."""
    return SessionRow(
        token_hash=name.encode(),
        user_id=user_id,
        csrf_hash=b"c",
        expires_at=expires,
        last_seen_at=expires,
    )


def _job(db: Session, status: str, days: int) -> UUID:
    """One finished or waiting job, aged.

    Returns:
        The id.
    """
    job = Job(
        kind="parse_import",
        payload={},
        status=status,
        run_after=_NOW,
        finished_at=None if status == "queued" else _NOW - timedelta(days=days),
    )
    db.add(job)
    db.flush()
    return job.id
