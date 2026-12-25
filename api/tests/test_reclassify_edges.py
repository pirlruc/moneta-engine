"""Edges of a reclassify preview. Synthetic rows only."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from moneta.reading import uuid_of
from moneta.runs.parts import amount_of, parts_of, source_of, text_of
from moneta.runs.perform import _ids, perform
from moneta_contracts.enums import AllocationSource
from reclassify_support import queued_job
from test_worker import _db

_WHEN = datetime(2026, 6, 1, 12, tzinfo=UTC)


def test_missing_part_fields_fall_back() -> None:
    """A stored part with a hole still builds a draft."""
    assert text_of({}, "scope_code") == ""
    assert amount_of({}) == 0
    assert amount_of({"amount_minor": True}) == 0
    assert source_of({}) is AllocationSource.MODEL
    assert source_of({"source": "nope"}) is AllocationSource.MODEL
    assert not parts_of({})
    found = parts_of({"parts": ["x", {"scope_code": "joint"}]})
    assert found[0]["scope_code"] == "joint"


def test_payload_ids_are_optional() -> None:
    """A job payload without ids selects nothing."""
    assert _ids(None) == set()
    assert _ids("") == set()
    one = uuid4()
    assert _ids(str(one)) == {one}
    assert uuid_of(None) is None
    assert uuid_of(str(one)) == one


def test_a_job_without_a_run_is_refused() -> None:
    """The worker refuses a payload it cannot apply."""
    with _db() as db:
        other = queued_job("nope", {}, _WHEN)
        with pytest.raises(ValueError):
            perform(db, other, _WHEN)
        missing = queued_job("apply_reclassify_run", {}, _WHEN)
        with pytest.raises(ValueError):
            perform(db, missing, _WHEN)
