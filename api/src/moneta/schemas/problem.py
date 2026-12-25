"""The problem body, as the document describes it."""

from pydantic import Field

from moneta.errors import ErrorCode
from moneta.schemas.base import View
from moneta_contracts.errors import FieldError


class Problem(View):
    """RFC 9457 problem details, a stable `code`, and the fields at fault."""

    type: str
    title: str
    status: int
    code: ErrorCode
    errors: list[FieldError] = Field(default_factory=list)
