"""Rule and group payloads. A rule never confirms a line."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

_Name = Annotated[str, Field(min_length=1, max_length=120)]
_Note = Annotated[str, Field(max_length=200)]
_Ids = Annotated[list[UUID], Field(min_length=1, max_length=500)]
_Order = Annotated[list[UUID], Field(max_length=500)]


class RuleBody(BaseModel):
    """A new rule. Priority is omitted to place it last."""

    model_config = ConfigDict(extra="forbid")

    name: _Name
    description: str | None = None
    group_id: UUID | None = None
    match: dict[str, object]
    action: dict[str, object]
    enabled: bool = True
    priority: int | None = None
    change_note: _Note | None = None


class RulePatch(BaseModel):
    """Fields a rule edit may change. `If-Match` carries the version."""

    model_config = ConfigDict(extra="forbid")

    name: _Name | None = None
    description: str | None = None
    group_id: UUID | None = None
    clear_group: bool = False
    match: dict[str, object] | None = None
    action: dict[str, object] | None = None
    enabled: bool | None = None
    priority: int | None = None
    change_note: _Note | None = None


class ReorderBody(BaseModel):
    """Every active rule id, in the new order."""

    model_config = ConfigDict(extra="forbid")

    ruleset_version: int
    ordered_ids: _Order


class BulkBody(BaseModel):
    """One change applied to every listed rule, or to none of them."""

    model_config = ConfigDict(extra="forbid")

    ids: _Ids
    op: Literal["enable", "disable", "archive", "move"]
    group_id: UUID | None = None


class RestoreBody(BaseModel):
    """The historical version to copy forward. History itself is not rewritten."""

    model_config = ConfigDict(extra="forbid")

    version: int
    change_note: _Note | None = None


class GroupBody(BaseModel):
    """A folder of rules. Evaluation order stays the global priority."""

    model_config = ConfigDict(extra="forbid")

    name: _Name
    description: str | None = None
    sort: int = 0
    enabled: bool = True


class GroupPatch(BaseModel):
    """Fields a group edit may change."""

    model_config = ConfigDict(extra="forbid")

    name: _Name | None = None
    description: str | None = None
    sort: int | None = None
    enabled: bool | None = None
