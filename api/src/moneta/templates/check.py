"""Reject a template whose parts cannot be allocated or name unknown codes."""

from collections.abc import Sequence

from sqlalchemy.orm import Session as DbSession

from moneta.ledger.codes import resolve
from moneta_contracts.api import AllocationDraft
from moneta_contracts.enums import AllocationSource
from moneta_contracts.errors import ContractInvalid
from moneta_contracts.templates import TemplatePart, check_template


def ready(db: DbSession, parts: Sequence[TemplatePart]) -> str | None:
    """Check the shape and the codes.

    Returns:
        A problem code, or None when the parts can be stored.
    """
    code = shape(parts)
    if code is not None:
        return code
    return _codes(db, parts)


def shape(parts: Sequence[TemplatePart]) -> str | None:
    """Check that the parts can be allocated.

    Returns:
        A problem code, or None.
    """
    try:
        check_template(parts)
    except ContractInvalid as exc:
        return exc.errors[0].code
    return None


def _codes(db: DbSession, parts: Sequence[TemplatePart]) -> str | None:
    """Resolve every scope, category, subcategory, and tag.

    Returns:
        A problem code, or None.
    """
    drafts = [_draft(part) for part in parts]
    found = resolve(db, drafts)
    if isinstance(found, str):
        return found
    return None


def _draft(part: TemplatePart) -> AllocationDraft:
    """A one-unit draft so code resolution can run.

    Returns:
        The draft.
    """
    payload: dict[str, object] = {
        "amount_minor": 1,
        "source": AllocationSource.TEMPLATE.value,
        "note": None,
    }
    payload.update(_copied(part))
    return AllocationDraft.model_validate(payload)


def _copied(part: TemplatePart) -> dict[str, object]:
    """The codes a resolver looks up.

    Returns:
        The fields copied from the part.
    """
    return {
        "scope_code": part.scope_code,
        "category_code": part.category_code,
        "subcategory_code": part.subcategory_code,
        "beneficiary_id": None if part.beneficiary_id is None else str(part.beneficiary_id),
        "tags": list(part.tags),
    }
