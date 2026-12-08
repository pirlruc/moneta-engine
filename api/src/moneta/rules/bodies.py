"""Rule and group payloads. A rule never confirms a line."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

_NAME = Field(min_length=1, max_length=120)
_OPTIONAL_NAME = Field(default=None, min_length=1, max_length=120)
_NOTE = Field(default=None, max_length=200)


class RuleBody(BaseModel):
    """A new rule. Priority is omitted to place it last."""

    model_config = ConfigDict(extra="forbid")

    name: str = _NAME
    description: str | None = None
    group_id: UUID | None = None
    match: dict[str, object]
    action: dict[str, object]
    enabled: bool = True
    priority: int | None = None
    change_note: str | None = _NOTE


class RulePatch(BaseModel):
    """Fields a rule edit may change. `If-Match` carries the version."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = _OPTIONAL_NAME
    description: str | None = None
    group_id: UUID | None = None
    clear_group: bool = False
    match: dict[str, object] | None = None
    action: dict[str, object] | None = None
    enabled: bool | None = None
    priority: int | None = None
    change_note: str | None = _NOTE


class ReorderBody(BaseModel):
    """Every active rule id, in the new order."""

    model_config = ConfigDict(extra="forbid")

    ruleset_version: int
    ordered_ids: list[UUID] = Field(max_length=500)


class BulkBody(BaseModel):
    """One change applied to every listed rule, or to none of them."""

    model_config = ConfigDict(extra="forbid")

    ids: list[UUID] = Field(min_length=1, max_length=500)
    op: Literal["enable", "disable", "archive", "move"]
    group_id: UUID | None = None


class RestoreBody(BaseModel):
    """The historical version to copy forward. History itself is not rewritten."""

    model_config = ConfigDict(extra="forbid")

    version: int
    change_note: str | None = _NOTE


class GroupBody(BaseModel):
    """A folder of rules. Evaluation order stays the global priority."""

    model_config = ConfigDict(extra="forbid")

    name: str = _NAME
    description: str | None = None
    sort: int = 0
    enabled: bool = True


class GroupPatch(BaseModel):
    """Fields a group edit may change."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = _OPTIONAL_NAME
    description: str | None = None
    sort: int | None = None
    enabled: bool | None = None
