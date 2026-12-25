"""One builder of the pipeline input, used by every caller that proposes labels."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from types import MappingProxyType
from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from moneta.models import ModelRun, Scope, SplitTemplate
from moneta.pipeline.candidates import link_context
from moneta.pipeline.past import history
from moneta.pipeline.subjects import Subject
from moneta.rules.document import ruleset_version
from moneta.rules.facts import sign_of
from moneta.rules.sources import compile_active
from moneta_classify.link_model import ParentPart
from moneta_classify.model import MemoryModel
from moneta_classify.pipeline_types import PipelineInput, PipelineLine
from moneta_classify.rule_eval import CompiledRuleset
from moneta_contracts.rule_actions import SplitAction
from moneta_contracts.templates import TemplatePart

_FLOOR = Decimal("0.850")
_PARTS: TypeAdapter[list[TemplatePart]] = TypeAdapter(list[TemplatePart])
_NO_PARTS: Mapping[str, Sequence[ParentPart]] = MappingProxyType({})


@dataclass(frozen=True)
class Built:
    """The pipeline input and what is needed to present its proposals."""

    data: PipelineInput
    ruleset_version: int
    capped: frozenset[tuple[str, str]]
    personal_scopes: Mapping[str, UUID]
    model_version: str | None


def build_input(
    db: DbSession,
    subjects: Sequence[Subject],
    held: Mapping[str, Sequence[ParentPart]] = _NO_PARTS,
    *,
    seconds: int,
    model: tuple[str, MemoryModel] | None = None,
) -> Built:
    """Read once everything the pipeline needs for these lines.

    Args:
        db: The session. Its current transaction gets a statement time limit.
        subjects: The lines to label.
        held: Parts already decided for some of them. A fee or refund follows those.
        seconds: The longest one of the reads may take.
        model: The version and the fitted model. Only the worker has one.

    Returns:
        The input.
    """
    db.execute(select(func.set_config("statement_timeout", f"{seconds}s", True)))
    # The version comes first, so that older rules are never stamped with a newer one.
    version = ruleset_version(db)
    rules = compile_active(db)
    templates = _templates(db, rules)
    voted = history(db, subjects)
    links, prior = link_context(db, subjects, held)
    lines = tuple(_pipe(item, prior) for item in subjects)
    named, fitted = model or (None, None)
    data = PipelineInput(lines, rules, voted.past, fitted, templates, links, _threshold(db))
    return Built(data, version, voted.capped, _personal(db), named)


def _pipe(subject: Subject, prior: frozenset[str]) -> PipelineLine:
    """Build one pipeline line.

    Returns:
        The line.
    """
    link = subject.link
    fx = replace(link.fx, prior_fx=link.key.merchant_key in prior)
    return PipelineLine(
        replace(link, fx=fx),
        sign_of(link.amount_minor),
        subject.owner.kind,
        subject.owner.scope_code,
    )


def _threshold(db: DbSession) -> Decimal:
    """Read the high-confidence line of the active model. It is never below 0.850.

    Returns:
        The threshold.
    """
    stmt = select(ModelRun.thresholds).where(ModelRun.active.is_(True))
    stored = db.scalars(stmt).first() or {}
    try:
        value = Decimal(stored.get("high_confidence_threshold", ""))
    except InvalidOperation:
        return _FLOOR
    return max(value, _FLOOR) if value.is_finite() else _FLOOR


def _templates(db: DbSession, rules: CompiledRuleset) -> dict[str, list[TemplatePart]]:
    """Read the templates that the split rules name.

    Returns:
        The parts, keyed by template id.
    """
    named = {
        rule.action.template_id for rule in rules.rules if isinstance(rule.action, SplitAction)
    }
    if not named:
        return {}
    stmt = select(SplitTemplate).where(SplitTemplate.id.in_(named))
    return {str(row.id): _PARTS.validate_python(row.parts) for row in db.scalars(stmt)}


def _personal(db: DbSession) -> dict[str, UUID]:
    """Map each personal scope to the member who owns it.

    Returns:
        The owners, by scope code.
    """
    stmt = select(Scope.code, Scope.member_id).where(Scope.kind == "personal")
    return {code: member for code, member in db.execute(stmt) if member is not None}
