"""What every response model shares."""

from pydantic import BaseModel, ConfigDict
from pydantic.config import JsonDict


def _open_to_new_fields(schema: JsonDict) -> None:
    """Keep the document from telling a client to refuse a field added later."""
    schema.pop("additionalProperties", None)


class View(BaseModel):
    """One JSON object the API sends.

    A key that the model does not name is an error here, so a route and its model cannot drift.
    """

    model_config = ConfigDict(extra="forbid", json_schema_extra=_open_to_new_fields)


class Page[T](View):
    """One page of a list, and the cursor of the next one."""

    items: list[T]
    next_cursor: str | None


class StatusView(View):
    """The answer of a probe."""

    status: str
