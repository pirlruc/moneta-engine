"""Why a row was proposed, kept from staging so that a confirmed line can say it."""

from dataclasses import dataclass
from uuid import UUID

from moneta.models import ImportRow
from moneta_classify.pipeline_types import PipelineProposal


@dataclass(frozen=True)
class Provenance:
    """The rule or the model behind the allocations of one row."""

    rule_id: UUID | None = None
    rule_version: int | None = None
    model_version: str | None = None


def explanation_of(proposal: PipelineProposal, source: object) -> dict[str, object]:
    """Describe the step that decided. The rule trace is not stored.

    Args:
        proposal: What the pipeline said, with its explanation.
        source: The source of the stored proposal. Carried overlap rows replace the pipeline's.

    Returns:
        The document stored on the inbox row.
    """
    why: dict[str, object] = {"step": source}
    rule = None if proposal.explanation is None else proposal.explanation.rule
    if source == "rule" and rule is not None:
        why["rule_id"] = rule.rule_id
        why["rule_version"] = rule.version
    return why


def provenance_of(row: ImportRow) -> Provenance:
    """Read what a confirmation copies to the allocations.

    A proposal that a person edited, or that came from legacy rows, names no rule and no model.

    Returns:
        The provenance, empty when the row has none.
    """
    why = row.explanation or {}
    source = (row.proposal or {}).get("source")
    if source == "model":
        return Provenance(model_version=_text(why.get("model_version")))
    rule_id = _text(why.get("rule_id"))
    version = why.get("rule_version")
    if source != "rule" or rule_id is None or not isinstance(version, int):
        return Provenance()
    return Provenance(UUID(rule_id), version)


def _text(value: object) -> str | None:
    """Return the value when it is a string."""
    return value if isinstance(value, str) else None
