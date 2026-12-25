"""The line a draft or an explanation sees. Building it does not register a line."""

from dataclasses import dataclass
from datetime import date

from moneta.models import Txn
from moneta_classify.link_model import FxTrace, LineKey, LinkLine
from moneta_classify.pipeline_types import PipelineLine
from moneta_classify.rule_line import LineAccount, LineText, RuleLine
from moneta_contracts.enums import TxnType


@dataclass(frozen=True)
class Staged:
    """The fields a staged document must carry before it can be scored."""

    description: str
    merchant: str
    txn_type: str
    amount: int
    booked: date


def sign_of(amount_minor: int) -> str:
    """Return debit or credit from the sign of the amount.

    Returns:
        `debit` when the amount is negative.
    """
    if amount_minor < 0:
        return "debit"
    return "credit"


def txn_line(txn: Txn, kind: str) -> RuleLine:
    """Build the facts a confirmed line contributes.

    Returns:
        The line. Nothing is written.
    """
    text = LineText(txn.description_norm, txn.merchant_key)
    account = LineAccount(str(txn.account_id), kind, txn.txn_type)
    return RuleLine(
        text,
        account,
        sign_of(txn.amount_minor),
        txn.amount_minor,
        txn.original_currency,
        txn.value_date,
    )


def pipeline_line(txn: Txn, kind: str, scope: str) -> PipelineLine:
    """Build the facts the classification pipeline reads from a registered line.

    Returns:
        The line. Nothing is written.
    """
    link = link_line(txn, FxTrace(txn.original_currency))
    return PipelineLine(link, sign_of(txn.amount_minor), kind, scope)


def link_line(txn: Txn, fx: FxTrace) -> LinkLine:
    """Describe a registered line to the linkers.

    Returns:
        The line.
    """
    return LinkLine(
        str(txn.id),
        LineKey(str(txn.account_id), txn.merchant_key),
        txn.value_date,
        txn.description_norm,
        TxnType(txn.txn_type),
        txn.amount_minor,
        fx,
    )


def staged_of(payload: dict[str, object]) -> Staged | None:
    """Read a staged document. A broken document is skipped.

    Returns:
        The fields, or None.
    """
    description = _text(payload, "description_norm")
    merchant = _text(payload, "merchant_key")
    txn_type = _text(payload, "txn_type")
    value = _text(payload, "value_date")
    amount = payload.get("amount_minor")
    if description is None or merchant is None or txn_type is None or value is None:
        return None
    if not isinstance(amount, int):
        return None
    try:
        booked = date.fromisoformat(value[:10])
    except ValueError:
        return None
    return Staged(description, merchant, txn_type, amount, booked)


def _text(payload: dict[str, object], key: str) -> str | None:
    """Read one string field.

    Returns:
        The text, or None.
    """
    value = payload.get(key)
    if isinstance(value, str):
        return value
    return None
