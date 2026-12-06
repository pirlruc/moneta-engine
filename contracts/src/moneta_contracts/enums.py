"""Closed vocabularies shared by the API and the parsers."""

from enum import StrEnum


class Locale(StrEnum):
    """Interface language stored on a user."""

    PT_PT = "pt-PT"
    EN = "en"


class MemberKind(StrEnum):
    """Who a household member is."""

    ADULT = "adult"
    CHILD = "child"
    PET = "pet"
    OTHER = "other"


class ScopeKind(StrEnum):
    """Whether a cost is shared or personal."""

    JOINT = "joint"
    PERSONAL = "personal"


class AccountKind(StrEnum):
    """Kind of account a line is imported from."""

    CHECKING = "checking"
    CREDIT_CARD = "credit_card"
    CASH = "cash"
    INVESTMENT = "investment"
    EXTERNAL = "external"


class CategoryKind(StrEnum):
    """How a category affects totals."""

    EXPENSE = "expense"
    INCOME = "income"
    TRANSFER = "transfer"
    INVESTMENT = "investment"
    SETTLEMENT = "settlement"
    WITHDRAWAL = "withdrawal"


class BudgetClass(StrEnum):
    """The two spending rates, plus none for non-expense categories."""

    FIXED = "fixed"
    DISCRETIONARY = "discretionary"
    NONE = "none"


class TxnType(StrEnum):
    """Normalized type of a source line."""

    REFUND = "refund"
    PURCHASE = "purchase"
    DIRECT_DEBIT = "direct_debit"
    WITHDRAWAL = "withdrawal"
    FX_FEE = "fx_fee"
    FEE = "fee"
    TAX = "tax"
    SOCIAL_SECURITY = "social_security"
    BILL_PAYMENT = "bill_payment"
    INVESTMENT = "investment"
    TRANSFER_OUT = "transfer_out"
    TRANSFER_IN = "transfer_in"
    OTHER = "other"


class Sign(StrEnum):
    """Direction of a line, independent of the amount's sign."""

    DEBIT = "debit"
    CREDIT = "credit"


class AllocationSource(StrEnum):
    """Where an allocation's labels came from."""

    RULE = "rule"
    HISTORY = "history"
    MODEL = "model"
    MANUAL = "manual"
    LEGACY = "legacy"
    INHERITED = "inherited"
    TEMPLATE = "template"


class ConfidenceBand(StrEnum):
    """Highlight only. A band never confirms a line."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class LinkType(StrEnum):
    """Relationship between two registered lines."""

    FX_FEE = "fx_fee"
    REFUND = "refund"
    CARD_SETTLEMENT = "card_settlement"
    CASH_WITHDRAWAL = "cash_withdrawal"


class TagKind(StrEnum):
    """Free-form tag grouping."""

    TRIP = "trip"
    EVENT = "event"
    PROJECT = "project"
    PERSON = "person"
    OTHER = "other"


class RuleOrigin(StrEnum):
    """How a rule was created."""

    MANUAL = "manual"
    FROM_TRANSACTION = "from_transaction"
    SUGGESTION = "suggestion"
    IMPORTED = "imported"


class MatchField(StrEnum):
    """A condition leaf's field."""

    DESCRIPTION = "description"
    MERCHANT = "merchant"
    ACCOUNT = "account"
    ACCOUNT_KIND = "account_kind"
    TXN_TYPE = "txn_type"
    SIGN = "sign"
    AMOUNT = "amount"
    ORIGINAL_CURRENCY = "original_currency"
    DAY_OF_MONTH = "day_of_month"
    VALUE_DATE = "value_date"


class PartKind(StrEnum):
    """How a split-template part takes its amount."""

    FIXED = "fixed"
    PERCENT = "percent"
    RATIO = "ratio"
    REMAINDER = "remainder"
