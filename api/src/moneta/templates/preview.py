"""Preview a split. The result is a proposal, not a ledger row."""

from collections.abc import Sequence

from sqlalchemy.orm import Session as DbSession

from moneta.ledger.outcome import Outcome
from moneta.models import SplitTemplate
from moneta.templates.bodies import PreviewBody
from moneta.templates.check import shape
from moneta.templates.dump import draft_json, stored_parts
from moneta_classify.splitter import apply_template
from moneta_contracts.errors import ContractInvalid
from moneta_contracts.templates import TemplatePart


def preview_template(db: DbSession, body: PreviewBody) -> Outcome:
    """Apply a template to one amount.

    Returns:
        The proposed parts, or a refusal.
    """
    parts = _parts(db, body)
    if isinstance(parts, Outcome):
        return parts
    built = _apply(body.amount_minor, parts)
    if isinstance(built, str):
        return Outcome(422, built, {})
    return Outcome(200, None, {"allocations": built})


def _parts(db: DbSession, body: PreviewBody) -> Sequence[TemplatePart] | Outcome:
    """The parts to apply, from the body or from a saved template.

    Returns:
        The parts, or a refusal.
    """
    if body.parts is not None:
        return body.parts
    if body.template_id is None:
        return Outcome(422, "invalid_body", {})
    row = db.get(SplitTemplate, body.template_id)
    if row is None:
        return Outcome(404, "not_found", {})
    stored = stored_parts(list(row.parts))
    if stored is None:
        return Outcome(422, "invalid_body", {})
    return stored


def _apply(amount: int, parts: Sequence[TemplatePart]) -> list[dict[str, object]] | str:
    """Allocate the amount.

    Returns:
        The drafts, or a problem code.
    """
    code = shape(parts)
    if code is not None:
        return code
    try:
        drafts = apply_template(amount, parts)
    except ContractInvalid as exc:
        return exc.errors[0].code
    return [draft_json(draft) for draft in drafts]
