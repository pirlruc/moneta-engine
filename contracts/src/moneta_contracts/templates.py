"""Split templates. Parts are fixed, percent, ratio, or a single remainder."""

from collections.abc import Sequence
from typing import Annotated

from pydantic import Field

from moneta_contracts.errors import ContractInvalid, FieldError
from moneta_contracts.labels import CategoryTarget
from moneta_contracts.money import Minor, ShareBp

_BP = 10_000


class FixedPart(CategoryTarget):
    """A constant number of minor units, with the total's sign applied later."""

    part: Annotated[str, Field(pattern="^fixed$")]
    minor: Annotated[Minor, Field(ge=0)]


class PercentPart(CategoryTarget):
    """A share in basis points."""

    part: Annotated[str, Field(pattern="^percent$")]
    bp: ShareBp


class RatioPart(CategoryTarget):
    """A positive weight. The weights share whatever remains."""

    part: Annotated[str, Field(pattern="^ratio$")]
    weight: Annotated[Minor, Field(gt=0)]


class RemainderPart(CategoryTarget):
    """Whatever is left after the other parts. At most one per template."""

    part: Annotated[str, Field(pattern="^remainder$")]


_Parts = FixedPart | PercentPart | RatioPart | RemainderPart
TemplatePart = Annotated[_Parts, Field(discriminator="part")]


def check_template(parts: Sequence[TemplatePart]) -> None:
    """Reject a template whose parts cannot be allocated exactly.

    Raises:
        ContractInvalid: The parts are empty, mixed, or do not sum to the line.
    """
    errors = _template_errors(parts)
    if errors:
        raise ContractInvalid(errors)


def _template_errors(parts: Sequence[TemplatePart]) -> list[FieldError]:
    """Collect every reason a template cannot be allocated.

    Returns:
        The field errors, empty when the template can be allocated.
    """
    errors: list[FieldError] = []
    if not parts:
        errors.append(FieldError(pointer="/parts", code="empty", message="a template needs a part"))
    errors.extend(_remainder_errors(parts))
    errors.extend(_share_errors(parts))
    return errors


def _remainder_errors(parts: Sequence[TemplatePart]) -> list[FieldError]:
    """Record an error when a template has two remainders.

    Returns:
        One error, or an empty list.
    """
    remainders = [index for index, part in enumerate(parts) if isinstance(part, RemainderPart)]
    if len(remainders) <= 1:
        return []
    return [
        FieldError(
            pointer=f"/parts/{remainders[1]}",
            code="two_remainders",
            message="a template has at most one remainder",
        )
    ]


def _percent_parts(parts: Sequence[TemplatePart]) -> list[PercentPart]:
    """Return the percent parts."""
    return [part for part in parts if isinstance(part, PercentPart)]


def _ratio_parts(parts: Sequence[TemplatePart]) -> list[RatioPart]:
    """Return the ratio parts."""
    return [part for part in parts if isinstance(part, RatioPart)]


def _remainder_parts(parts: Sequence[TemplatePart]) -> list[RemainderPart]:
    """Return the remainder parts."""
    return [part for part in parts if isinstance(part, RemainderPart)]


def _share_errors(parts: Sequence[TemplatePart]) -> list[FieldError]:
    """Record mixed shares and percent totals that cannot allocate.

    Returns:
        The share errors.
    """
    percents = [part.bp for part in _percent_parts(parts)]
    ratios = _ratio_parts(parts)
    remainders = _remainder_parts(parts)
    errors: list[FieldError] = []
    if percents and ratios:
        errors.append(
            FieldError(
                pointer="/parts",
                code="mixed_shares",
                message="use percents or ratios, not both",
            )
        )
    if _percent_mismatch(percents, has_remainder=bool(remainders), has_ratio=bool(ratios)):
        errors.append(
            FieldError(
                pointer="/parts",
                code="percent_sum",
                message="percents sum to 10000 basis points when nothing is left over",
            )
        )
    return errors


def _percent_mismatch(percents: list[int], *, has_remainder: bool, has_ratio: bool) -> bool:
    """Compare a percent total with the whole line.

    Returns:
        Whether the percents exceed the line or leave an unnamed gap.
    """
    if not percents:
        return False
    total = sum(percents)
    if total > _BP:
        return True
    return not has_remainder and not has_ratio and total != _BP
