"""Copy a parent's split onto a child amount. The child is not registered."""

from collections.abc import Sequence

from moneta_classify.link_model import InheritedAllocation, ParentPart
from moneta_classify.splitter import allocate
from moneta_contracts.api import AllocationDraft
from moneta_contracts.enums import AllocationSource
from moneta_contracts.templates import RatioPart


def inherit(total_minor: int, parts: Sequence[ParentPart]) -> list[InheritedAllocation]:
    """Split `total_minor` in the parent's ratios.

    Returns:
        One inherited draft per non-zero parent part. Empty when the parent has none.
    """
    weights = [part for part in parts if part.amount_minor != 0]
    if not weights:
        return []
    ratios = [_ratio(part) for part in weights]
    amounts = allocate(total_minor, ratios)
    return [_inherited(part, amount) for part, amount in zip(weights, amounts, strict=True)]


def _ratio(part: ParentPart) -> RatioPart:
    """Use the parent's magnitude as the weight.

    Returns:
        The ratio part.
    """
    return RatioPart(
        part="ratio",
        weight=abs(part.amount_minor),
        scope_code=part.scope_code,
        category_code=part.category_code,
        subcategory_code=part.subcategory_code,
    )


def _inherited(part: ParentPart, amount: int) -> InheritedAllocation:
    """Pair an amount with the parent's labels and confidence.

    Returns:
        The draft.
    """
    draft = AllocationDraft(
        amount_minor=amount,
        scope_code=part.scope_code,
        category_code=part.category_code,
        subcategory_code=part.subcategory_code,
        source=AllocationSource.INHERITED,
    )
    return InheritedAllocation(draft, part.confidence)
