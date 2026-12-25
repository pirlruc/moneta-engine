"""Judge again the rows that were skipped as duplicates of something that is gone."""

from uuid import UUID

from sqlalchemy.orm import Session as DbSession

from moneta.models import ImportBatch, ImportRow
from moneta.staging.decide import RowFate, fates
from moneta_contracts.statements import ParsedLine
from moneta_ingest.fingerprint import NormalizedLine

_SHOWN = (
    "booking_date",
    "value_date",
    "description",
    "amount_minor",
    "currency",
    "balance_after_minor",
)


def reopen_duplicates(db: DbSession, account_id: UUID, rows: list[ImportRow]) -> int:
    """Return each row to the inbox, unless it is still a duplicate. The oldest file is first.

    The caller holds the locks of the batches.

    Returns:
        How many rows are pending again.
    """
    reopened = 0
    for row, batch in sorted(_with_batch(db, rows), key=_age):
        fate = _judge(db, account_id, row)
        row.duplicate_of_txn_id = fate.duplicate_of_txn_id
        row.duplicate_of_row_id = fate.duplicate_of_row_id
        if fate.status == "pending":
            _reopen(row, batch, fate)
            reopened += 1
        db.flush()
    return reopened


def _with_batch(db: DbSession, rows: list[ImportRow]) -> list[tuple[ImportRow, ImportBatch]]:
    """Pair each row with its batch.

    Returns:
        The pairs.
    """
    return [(row, db.get_one(ImportBatch, row.batch_id)) for row in rows]


def _age(pair: tuple[ImportRow, ImportBatch]) -> tuple[float, int]:
    """Order rows by the age of their file and their place in it.

    Returns:
        The sort key.
    """
    row, batch = pair
    return batch.created_at.timestamp(), row.row_no


def _judge(db: DbSession, account_id: UUID, row: ImportRow) -> RowFate:
    """Compare one stored row with the ledger and the other open batches.

    Returns:
        The fate.
    """
    shown = {key: row.parsed.get(key) for key in _SHOWN}
    line = ParsedLine.model_validate({**shown, "row_no": row.row_no})
    norm = NormalizedLine(
        str(row.parsed.get("description_norm")),
        str(row.parsed.get("txn_type")),
        str(row.parsed.get("merchant_key")),
        None,
        row.fingerprint,
        row.occurrence,
    )
    return fates(db, account_id, [line], [norm])[0]


def _reopen(row: ImportRow, batch: ImportBatch, fate: RowFate) -> None:
    """Put a row and its batch back in front of a person."""
    row.status = "pending"
    row.skip_reason = None
    if fate.possible_duplicate_of is not None:
        row.proposal = {
            **(row.proposal or {}),
            "possible_duplicate_of": str(fate.possible_duplicate_of),
        }
    batch.status = "open"
    batch.done_at = None
