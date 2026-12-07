"""Turn a pipeline line into the rows the later steps already understand."""

from decimal import Decimal

from moneta_classify.features import Sample, SampleLabel, SampleText
from moneta_classify.pipeline_types import PipelineLine
from moneta_classify.rule_line import LineAccount, LineText, RuleLine


def as_sample(line: PipelineLine) -> Sample:
    """Build a model row. Its label is only a placeholder.

    Returns:
        The sample. Scoring it does not register the line.
    """
    link = line.link
    return Sample(
        text=SampleText(
            link.description_norm,
            link.key.merchant_key,
            link.txn_type.value,
            link.key.account_id,
            line.sign,
        ),
        label=SampleLabel(line.default_scope, "varias", None),
        amount_minor=link.amount_minor,
        value_date=link.value_date,
        weight=Decimal("1"),
    )


def as_rule(line: PipelineLine) -> RuleLine:
    """Build the facts a rule can read.

    Returns:
        The rule line.
    """
    link = line.link
    return RuleLine(
        text=LineText(link.description_norm, link.key.merchant_key),
        account=LineAccount(link.key.account_id, line.account_kind, link.txn_type.value),
        sign=line.sign,
        amount_minor=link.amount_minor,
        original_currency=link.fx.original_currency,
        value_date=link.value_date,
    )
