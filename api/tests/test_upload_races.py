"""Two uploads that arrive together leave one batch and one pending line."""

import threading
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from import_support import _CSV, _EXTRA, _household, _object, _session
from moneta.models import ImportBatch, ImportRow
from moneta.staging.decide import RowFate, fates
from moneta_contracts.statements import ParsedLine
from moneta_ingest.fingerprint import NormalizedLine
from upload_support import held_parser, together


def test_two_copies_at_once_make_one_batch(account: tuple[TestClient, str], tmp_path: Path) -> None:
    """Both are parsed. One is stored, and the other is told which batch won."""
    with _household(account) as (client, _username, created), held_parser(tmp_path) as held:
        sent = together(client, created, [held.data, held.data])
        held.wait(parses=2)
        held.release()
        (first, won), (second, lost) = sorted(item.result() for item in sent)
        assert (first, second) == (201, 409)
        errors = _object(lost)["errors"]
        assert isinstance(errors, list)
        assert errors[0]["message"] == _object(won)["id"]


def test_two_overlapping_files_keep_one_pending_line(
    account: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The second file compares against the first one, not against the state before it."""
    both = threading.Event()
    seen: list[int] = []

    def slow(
        db: DbSession, account_id: UUID, lines: list[ParsedLine], norms: list[NormalizedLine]
    ) -> list[RowFate]:
        found = fates(db, account_id, lines, norms)
        seen.append(1)
        if len(seen) == 2:
            both.set()
        # Without a lock both uploads get here together. With one, the second is still waiting.
        both.wait(timeout=1)
        return found

    monkeypatch.setattr("moneta.staging.stage.fates", slow)
    with _household(account) as (client, _username, created):
        sent = together(client, created, [_CSV.encode(), _EXTRA.encode()])
        assert [item.result()[0] for item in sent] == [201, 201]
        assert _pending(created) == 2


def _pending(account_id: str) -> int:
    """Count pending inbox rows of one account.

    Returns:
        The count.
    """
    with _session() as db:
        stmt = (
            select(func.count())
            .select_from(ImportRow)
            .join(ImportBatch, ImportRow.batch_id == ImportBatch.id)
            .where(ImportBatch.account_id == account_id, ImportRow.status == "pending")
        )
        return int(db.scalar(stmt) or 0)
