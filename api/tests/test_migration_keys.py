"""Every foreign key has an index, or a reason not to (SQL-KEY-001)."""

from migration_support import Scratch, scratch_database

__all__ = ["scratch_database"]

_UNINDEXED = """
SELECT c.conrelid::regclass::text || '.' || a.attname
FROM pg_constraint c
JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
WHERE c.contype = 'f' AND NOT EXISTS (
  SELECT 1 FROM pg_index i
  WHERE i.indrelid = c.conrelid AND i.indkey[0] = c.conkey[1] AND i.indpred IS NULL
)
ORDER BY 1
"""
# Each points at a row that is disabled or archived and not deleted (users, accounts, taxonomy,
# the household, rules), or sits on a table that stays small: one row for each uploaded file, or
# the workbook rows after the cut-over.
_SMALL = [
    "account.default_scope_id",
    "allocation.beneficiary_id",
    "allocation.subcategory_id",
    "audit_log.user_id",
    "cashback_program.account_id",
    "import_batch.account_id",
    "import_batch.created_by",
    "import_batch.profile_id",
    "import_profile.account_id",
    "import_row.decided_by",
    "legacy_label_map.subcategory_id",
    "legacy_overlap.claimed_txn_id",
    "reclassify_run.created_by",
    "reclassify_run.rule_id",
    "rule.created_by",
    "rule.group_id",
    "rule.updated_by",
    "rule_revision.changed_by",
    "rule_suggestion.rule_id",
    "scope.member_id",
    "scope_share.member_id",
    "settlement_adjustment.payee_member_id",
    "settlement_adjustment.payer_member_id",
    "txn.confirmed_by",
]


def test_every_foreign_key_has_an_index_or_a_reason(scratch_database: Scratch) -> None:
    """A new key without an index fails here until it gets one or a reason."""
    scratch_database.upgrade("head")
    assert scratch_database.values(_UNINDEXED) == _SMALL
