"""Synthetic staged lines for the pipeline tests. Nothing here is registered."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

from moneta_classify.features import Sample
from moneta_classify.history_types import PastLine, PastPart
from moneta_classify.link_model import FxTrace, LineKey, LinkLine, StatementView
from moneta_classify.model import train_model
from moneta_classify.model_samples import SampleChoice, repeated_samples, sample_line
from moneta_classify.pipeline_types import LinkContext, PipelineInput, PipelineLine
from moneta_classify.rule_eval import SourceRule, compile_ruleset
from moneta_classify.rule_samples import CLASSIFY, group
from moneta_contracts.enums import TxnType
from moneta_contracts.rule_actions import SplitAction, TagAction
from moneta_contracts.templates import PercentPart

WHEN = date(2024, 6, 15)
TEMPLATE = UUID("00000000-0000-4000-8000-000000000010")


def mixed_batch() -> PipelineInput:
    """Withdrawal, rule, history, and a model line.

    Returns:
        The batch.
    """
    lines = (
        staged("cash", "ATM TESTE", "LEVANTAMENTO LOJA REGRA", TxnType.WITHDRAWAL, -5000),
        staged("rule", "LOJA HIST", "COMPRA LOJA REGRA"),
        staged("hist", "LOJA HIST", "COMPRA LOJA HIST"),
        staged("nova", "LOJA NOVA", "COMPRA LOJA CASA TESTE"),
    )
    return batch(lines, model=True)


def batch(
    lines: tuple[PipelineLine, ...],
    *,
    model: bool,
    include_split: bool = False,
    with_template: bool = True,
) -> PipelineInput:
    """The batch context. Past lines exist only for LOJA HIST.

    Returns:
        The input.
    """
    rules, templates = _rules(include_split, with_template)
    trained = train_model(repeated_samples()) if model else None
    return PipelineInput(
        lines=lines,
        rules=compile_ruleset(rules),
        past=_past(),
        model=trained,
        templates=templates,
        links=LinkContext((), frozenset({"CARD TESTE"}), {}),
        threshold=Decimal("0.85"),
    )


def plain(
    lines: tuple[PipelineLine, ...],
    context: LinkContext,
    *,
    model: bool = False,
) -> PipelineInput:
    """A batch with no rules.

    Returns:
        The input. A model is attached only when asked.
    """
    trained = train_model(_labeled()) if model else None
    return PipelineInput(lines, compile_ruleset(()), (), trained, {}, context, Decimal("0.85"))


def staged(
    line_id: str,
    merchant: str,
    description: str,
    txn: TxnType = TxnType.PURCHASE,
    amount: int = -1000,
) -> PipelineLine:
    """One synthetic staged line.

    Returns:
        The line.
    """
    return _build(line_id, merchant, description, _Shape(txn, amount, FxTrace()))


def foreign(line_id: str, merchant: str, description: str, amount: int) -> PipelineLine:
    """A purchase with a foreign-currency trace.

    Returns:
        The line.
    """
    return _build(line_id, merchant, description, _Shape(TxnType.PURCHASE, amount, FxTrace("USD")))


@dataclass(frozen=True)
class _Shape:
    """The transaction facts that are not part of the text."""

    txn: TxnType
    amount: int
    trace: FxTrace


def _build(line_id: str, merchant: str, description: str, shape: _Shape) -> PipelineLine:
    """Build one line.

    Returns:
        The line.
    """
    link = LinkLine(
        line_id,
        LineKey("acct_teste", merchant),
        WHEN,
        description,
        shape.txn,
        shape.amount,
        shape.trace,
    )
    return PipelineLine(link, "debit", "checking", "joint")


def statement() -> StatementView:
    """A statement due on the same day as the debit.

    Returns:
        The view.
    """
    return StatementView("st", 5000, WHEN)


def _rules(
    include_split: bool,
    with_template: bool,
) -> tuple[tuple[SourceRule, ...], dict[str, tuple[PercentPart, PercentPart]]]:
    """Choose the rules and, when asked, the split template.

    Returns:
        The rules and the templates.
    """
    if not include_split:
        return _classify_rules(), {}
    action = SplitAction(type="split", template_id=TEMPLATE)
    match = group((("description", "contains", "LOJA DIVISAO"),))
    templates = _templates() if with_template else {}
    return (SourceRule("dividir", 1, action, match),), templates


def _classify_rules() -> tuple[SourceRule, ...]:
    """A casa rule and a tag rule.

    Returns:
        The two rules.
    """
    match = group((("description", "contains", "LOJA REGRA"),))
    casa = SourceRule("regra_casa", 1, CLASSIFY, match)
    tag = TagAction(type="tag", tags=["viagem"])
    label = SourceRule("etiqueta", 2, tag, group((("description", "contains", "LOJA HIST"),)))
    return casa, label


def _templates() -> dict[str, tuple[PercentPart, PercentPart]]:
    """A 60/40 template.

    Returns:
        The template keyed by its id.
    """
    casa = PercentPart(scope_code="joint", category_code="casa", part="percent", bp=6000)
    comida = PercentPart(scope_code="personal", category_code="comida", part="percent", bp=4000)
    return {str(TEMPLATE): (casa, comida)}


def _past() -> tuple[PastLine, ...]:
    """Three confirmed casa lines.

    Returns:
        The lines.
    """
    part = PastPart("joint", "casa", None, -1000)
    return tuple(PastLine("LOJA HIST", "debit", date(2024, 1, 15), (part,)) for _ in range(3))


def _labeled() -> tuple[Sample, ...]:
    """Six imi lines and six comida lines.

    Returns:
        The rows.
    """
    imi = SampleChoice("imi", "COMPRA LOJA IMI TESTE", -1000)
    food = SampleChoice(None, "COMPRA LOJA COMIDA TESTE", -2500)
    casa = tuple(sample_line("LOJA IMI", "joint", "casa", WHEN, imi) for _ in range(6))
    comida = tuple(sample_line("LOJA COMIDA", "personal", "comida", WHEN, food) for _ in range(6))
    return casa + comida
