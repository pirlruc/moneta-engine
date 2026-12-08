"""Copy template parts without going through an untyped dump."""

import json

from pydantic import TypeAdapter, ValidationError

from moneta_contracts.api import AllocationDraft
from moneta_contracts.templates import (
    FixedPart,
    PercentPart,
    RatioPart,
    TemplatePart,
)


def part_json(part: TemplatePart) -> dict[str, object]:
    """Copy one part for the JSON column.

    Returns:
        The part document.
    """
    body = _label(part)
    body["part"] = part.part
    if isinstance(part, FixedPart):
        body["minor"] = part.minor
    elif isinstance(part, PercentPart):
        body["bp"] = part.bp
    elif isinstance(part, RatioPart):
        body["weight"] = part.weight
    return body


def draft_json(draft: AllocationDraft) -> dict[str, object]:
    """Copy one proposed allocation.

    Returns:
        The draft document.
    """
    body = _label(draft)
    body["amount_minor"] = draft.amount_minor
    body["note"] = draft.note
    body["source"] = draft.source.value
    return body


def stored_parts(raw: list[object]) -> list[TemplatePart] | None:
    """Read parts that were stored earlier.

    Returns:
        The parts, or None when the column is not a template.
    """
    try:
        return TypeAdapter(list[TemplatePart]).validate_json(json.dumps(raw))
    except (ValidationError, TypeError, ValueError):
        return None


def _label(part: TemplatePart | AllocationDraft) -> dict[str, object]:
    """Copy the scope and category a part names.

    Returns:
        The common document.
    """
    beneficiary = None if part.beneficiary_id is None else str(part.beneficiary_id)
    return {
        "scope_code": part.scope_code,
        "category_code": part.category_code,
        "subcategory_code": part.subcategory_code,
        "beneficiary_id": beneficiary,
        "tags": list(part.tags),
    }
