"""The problem body, as the document describes it."""

from typing import Annotated

from pydantic import Field
from pydantic.config import JsonDict

from moneta.errors import ErrorCode
from moneta.schemas.base import View
from moneta_contracts.errors import FieldError


def _name_codes(schema: JsonDict) -> None:
    """List the codes without closing the list, so that a new code is not a breaking change."""
    schema["description"] = "A stable word. Treat a code you do not know by its status."
    schema["x-extensible-enum"] = [code.value for code in ErrorCode]


class Problem(View):
    """RFC 9457 problem details, a stable `code`, and the fields at fault."""

    type: str
    title: str
    status: int
    code: Annotated[str, Field(json_schema_extra=_name_codes)]
    errors: list[FieldError] = Field(default_factory=list)
