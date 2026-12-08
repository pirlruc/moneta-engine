"""The outcome of one ledger mutation."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Outcome:
    """A status, a refusal code, and the JSON body."""

    status: int
    code: str | None
    body: dict[str, object]
