"""Contract failures that name a JSON Pointer."""

from pydantic import BaseModel, ConfigDict


class FieldError(BaseModel):
    """One invalid location in a payload."""

    model_config = ConfigDict(extra="forbid")

    pointer: str
    code: str
    message: str


class ContractInvalid(Exception):
    """A payload failed schema checks. `errors` is safe to return to the client."""

    def __init__(self, errors: list[FieldError]) -> None:
        self.errors = errors
        detail = errors[0].message if errors else "invalid"
        super().__init__(detail)


def join_pointer(parent: str, token: str) -> str:
    """Append one JSON Pointer token, escaping `~` and `/`.

    Returns:
        The parent pointer plus the escaped token.
    """
    escaped = token.replace("~", "~0").replace("/", "~1")
    return f"{parent}/{escaped}"
