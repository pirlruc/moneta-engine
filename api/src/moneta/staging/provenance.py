"""Why a row was proposed, kept from staging so that a confirmed line can say it."""

from dataclasses import dataclass
from uuid import UUID

from moneta.models import ImportRow
from moneta_classify.pipeline_types import Explanation, PipelineProposal


@dataclass(frozen=True)
class Provenance:
    """The rule or the model behind the allocations of one row."""

    rule_id: UUID | None = None
    rule_version: int | None = None
    model_version: str | None = None


def explanation_of(
    proposal: PipelineProposal,
    source: str,
    model_version: str | None,
) -> dict[str, object]:
    """Describe why a line was proposed. It holds codes, counts, shares, and ids only.

    The rule trace is not stored: it can be computed again.

    Args:
        proposal: What the pipeline said, with its explanation.
        source: The source of the stored proposal. Carried overlap rows replace the pipeline's.
        model_version: The model that was available, if any.

    Returns:
        The document stored on the inbox row.
    """
    why: dict[str, object] = {"step": source, "model_version": model_version}
    detail = proposal.explanation
    if detail is None or source != proposal.source:
        return why
    why["band"] = detail.band.value
    why["default_scope"] = detail.default_scope
    why["linker"] = detail.linker
    return why | _rule_of(source, detail) | _guess_of(detail)


def _rule_of(source: str, detail: Explanation) -> dict[str, object]:
    """Name the deciding rule, the tag rules, and what was noted about a rule.

    Returns:
        The fields.
    """
    rule = detail.rule
    if rule is None:
        return {}
    found: dict[str, object] = {"tag_rules": list(rule.tag_rules), "notes": list(rule.notes)}
    if source == "rule":
        found |= {"rule_id": rule.rule_id, "rule_version": rule.version}
    return found


def _guess_of(detail: Explanation) -> dict[str, object]:
    """Describe what history or the model saw, when one of them decided.

    Returns:
        The fields.
    """
    found: dict[str, object] = {}
    if detail.history is not None:
        found["history"] = {"count": detail.history.count, "share": str(detail.history.share)}
    if detail.model is not None:
        found["model"] = {
            "scopes": [[name, str(share)] for name, share in detail.model.scopes[:3]],
            "labels": [[name, str(share)] for name, share in detail.model.labels[:3]],
        }
    return found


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
