"""SQLAlchemy models. Importing this package registers every table."""

from moneta.models.accounts import Account, ImportBatch, ImportProfile
from moneta.models.allocations import Allocation, AllocationTag
from moneta.models.base import Base
from moneta.models.identity import AppUser, AuditLog, Session
from moneta.models.import_rows import ImportRow
from moneta.models.overlap import LegacyOverlap
from moneta.models.reporting import (
    CashbackEntry,
    CashbackProgram,
    ReferenceIncome,
    Setting,
    SettlementAdjustment,
)
from moneta.models.rule_tables import (
    Rule,
    RuleGroup,
    RuleLint,
    RuleRevision,
    RuleStat,
    RuleSuggestion,
)
from moneta.models.runs import Job, ModelRun, ReclassifyItem, ReclassifyRun, SplitTemplate
from moneta.models.statement import Statement
from moneta.models.taxonomy import (
    Category,
    HouseholdMember,
    LegacyLabelMap,
    MerchantAlias,
    Scope,
    ScopeShare,
    Subcategory,
    Tag,
)
from moneta.models.transactions import Txn, TxnLink

__all__ = [
    "Account",
    "Allocation",
    "AllocationTag",
    "AppUser",
    "AuditLog",
    "Base",
    "CashbackEntry",
    "CashbackProgram",
    "Category",
    "HouseholdMember",
    "ImportBatch",
    "ImportProfile",
    "ImportRow",
    "Job",
    "LegacyLabelMap",
    "LegacyOverlap",
    "MerchantAlias",
    "ModelRun",
    "ReclassifyItem",
    "ReclassifyRun",
    "ReferenceIncome",
    "Rule",
    "RuleGroup",
    "RuleLint",
    "RuleRevision",
    "RuleStat",
    "RuleSuggestion",
    "Scope",
    "ScopeShare",
    "Session",
    "Setting",
    "SettlementAdjustment",
    "SplitTemplate",
    "Statement",
    "Subcategory",
    "Tag",
    "Txn",
    "TxnLink",
]
