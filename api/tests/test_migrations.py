"""The revisions after 0.1.0 keep every row, can stop in the middle, and can go back."""

import migration_rows
import pytest
from sqlalchemy.exc import IntegrityError

from migration_support import RELEASED, VALIDATED, Scratch, scratch_database

__all__ = ["scratch_database"]

_AGAIN = """
INSERT INTO import_batch (account_id, profile_id, file_sha256, file_name, file_size,
  detected_type, status, stats, created_by, created_at)
SELECT account_id, profile_id, file_sha256, file_name, file_size,
  detected_type, :status, stats, created_by, created_at + interval '1 second'
FROM import_batch ORDER BY created_at LIMIT 1
"""
_INVALID = "SELECT indexrelid::regclass::text FROM pg_index WHERE NOT indisvalid"
_JOB = (
    "INSERT INTO job (kind, payload, run_after, dedupe_key) "
    "VALUES ('lint_rules', '{}', now(), 'lint_rules')"
)


def test_released_rows_survive_the_round_trip(scratch_database: Scratch) -> None:
    """A reverted file imported again does not stop the downgrade, and no row is lost."""
    scratch_database.upgrade(RELEASED)
    with scratch_database.connect() as connection:
        migration_rows.seed(connection)
    released = scratch_database.counts()
    scratch_database.upgrade("head")
    assert scratch_database.counts() == released
    scratch_database.run("UPDATE import_batch SET status = 'reverted'")
    scratch_database.run(_AGAIN, status="reverted")
    scratch_database.run(_AGAIN, status="open")
    seeded = scratch_database.counts()
    scratch_database.downgrade(RELEASED)
    assert scratch_database.counts() == seeded
    kept = scratch_database.values("SELECT status FROM import_batch WHERE file_sha256 = '\\x01'")
    assert kept == ["open"]
    scratch_database.upgrade("head")
    assert scratch_database.counts() == seeded
    assert not scratch_database.values(_INVALID)


def test_a_second_live_batch_of_one_file_is_refused(scratch_database: Scratch) -> None:
    """Only a reverted batch frees the file."""
    scratch_database.upgrade(RELEASED)
    with scratch_database.connect() as connection:
        migration_rows.seed(connection)
    scratch_database.upgrade("head")
    scratch_database.run("UPDATE import_batch SET status = 'open'")
    with pytest.raises(IntegrityError):
        scratch_database.run(_AGAIN, status="done")


def test_an_index_build_that_stopped_runs_again(scratch_database: Scratch) -> None:
    """A failed concurrent build leaves an invalid index, and the next run replaces it."""
    scratch_database.upgrade(VALIDATED)
    scratch_database.run(_JOB)
    scratch_database.run(_JOB)
    with pytest.raises(IntegrityError):
        scratch_database.upgrade("head")
    assert scratch_database.values(_INVALID) == ["uq_job_dedupe_key_queued"]
    assert scratch_database.values("SELECT version_num FROM alembic_version") == [VALIDATED]
    scratch_database.run("UPDATE job SET status = 'done' WHERE ctid = '(0,1)'")
    scratch_database.upgrade("head")
    assert not scratch_database.values(_INVALID)


def test_the_newest_active_model_stays_active(scratch_database: Scratch) -> None:
    """Older releases could leave two active runs. The index allows one."""
    scratch_database.upgrade(VALIDATED)
    for version, day in (("old", 1), ("new", 2)):
        scratch_database.run(
            "INSERT INTO model_run (version, trained_at, n_samples, metrics, thresholds, active)"
            " VALUES (:version, make_date(2026, 1, :day), 1, '{}', '{}', true)",
            version=version,
            day=day,
        )
    scratch_database.upgrade("head")
    assert scratch_database.values("SELECT version FROM model_run WHERE active") == ["new"]


def test_staged_rows_get_their_value_date(scratch_database: Scratch) -> None:
    """The inbox sorts on a column, so the upgrade fills it from the parsed document."""
    scratch_database.upgrade(RELEASED)
    with scratch_database.connect() as connection:
        migration_rows.seed(connection)
    scratch_database.run("""UPDATE import_row SET parsed = '{"value_date": "2024-01-02"}'""")
    scratch_database.run(
        "INSERT INTO import_row (batch_id, row_no, parsed, fingerprint, occurrence) "
        "SELECT batch_id, 2, '{}', fingerprint, 2 FROM import_row"
    )
    scratch_database.upgrade("head")
    assert scratch_database.values("SELECT value_date FROM import_row ORDER BY row_no") == [
        "2024-01-02",
        "None",
    ]
