"""Every success answer with a body declares its shape, or is on the list that shrinks.

The breaking-change check cannot see inside an untyped schema.
"""

from collections.abc import Iterator

from pydantic import BaseModel, Field

from moneta.errors import ErrorCode
from moneta.openapi_doc import build_document

# Operations whose success answer is not declared yet. Remove a line when you type one.
_UNTYPED = frozenset({
    "GET /api/v1/categories",
    "GET /api/v1/exports/transactions.csv",
    "GET /api/v1/import-profiles",
    "GET /api/v1/imports",
    "GET /api/v1/imports/{batch_id}",
    "GET /api/v1/jobs/{job_id}",
    "GET /api/v1/legacy-label-map",
    "GET /api/v1/merchant-aliases",
    "GET /api/v1/model",
    "GET /api/v1/reclassify-runs",
    "GET /api/v1/reclassify-runs/{run_id}",
    "GET /api/v1/reclassify-runs/{run_id}/items",
    "GET /api/v1/reports/annual",
    "GET /api/v1/reports/card-reconciliation",
    "GET /api/v1/reports/cash",
    "GET /api/v1/reports/cashback",
    "GET /api/v1/reports/dashboard",
    "GET /api/v1/reports/joint",
    "GET /api/v1/reports/members/{member_id}",
    "GET /api/v1/reports/tags",
    "GET /api/v1/reports/trends",
    "GET /api/v1/rule-groups",
    "GET /api/v1/rule-suggestions",
    "GET /api/v1/rules",
    "GET /api/v1/rules/{rule_id}",
    "GET /api/v1/rules/{rule_id}/revisions",
    "GET /api/v1/rules:export",
    "GET /api/v1/rules:lint",
    "GET /api/v1/split-templates",
    "GET /api/v1/staging/rows",
    "GET /api/v1/staging/summary",
    "GET /api/v1/tags",
    "GET /api/v1/transactions",
    "GET /api/v1/transactions/{txn_id}",
    "GET /api/v1/transactions/{txn_id}/explain",
    "PATCH /api/v1/categories/{category_id}",
    "PATCH /api/v1/legacy-label-map/{mapping_id}",
    "PATCH /api/v1/merchant-aliases/{alias_id}",
    "PATCH /api/v1/rule-groups/{group_id}",
    "PATCH /api/v1/rules/{rule_id}",
    "PATCH /api/v1/split-templates/{template_id}",
    "PATCH /api/v1/staging/rows/{row_id}",
    "PATCH /api/v1/subcategories/{subcategory_id}",
    "PATCH /api/v1/tags/{tag_id}",
    "PATCH /api/v1/transactions/{txn_id}",
    "POST /api/v1/categories",
    "POST /api/v1/categories/{category_id}/subcategories",
    "POST /api/v1/import-profiles",
    "POST /api/v1/imports",
    "POST /api/v1/imports/{batch_id}:reclassify",
    "POST /api/v1/imports/{batch_id}:revert",
    "POST /api/v1/legacy-label-map",
    "POST /api/v1/legacy-label-map:apply",
    "POST /api/v1/merchant-aliases",
    "POST /api/v1/model:retrain",
    "POST /api/v1/reclassify-runs",
    "POST /api/v1/reclassify-runs/{run_id}:apply",
    "POST /api/v1/reclassify-runs/{run_id}:revert",
    "POST /api/v1/rule-groups",
    "POST /api/v1/rule-suggestions/{suggestion_id}:accept",
    "POST /api/v1/rule-suggestions/{suggestion_id}:dismiss",
    "POST /api/v1/rules",
    "POST /api/v1/rules/from-transaction/{item_id}",
    "POST /api/v1/rules/{rule_id}:archive",
    "POST /api/v1/rules/{rule_id}:duplicate",
    "POST /api/v1/rules/{rule_id}:restore",
    "POST /api/v1/rules/{rule_id}:restore-revision",
    "POST /api/v1/rules:bulk",
    "POST /api/v1/rules:import",
    "POST /api/v1/rules:lint",
    "POST /api/v1/rules:reorder",
    "POST /api/v1/rules:test",
    "POST /api/v1/rules:validate",
    "POST /api/v1/split-templates",
    "POST /api/v1/split-templates:preview",
    "POST /api/v1/staging/rows/{row_id}:confirm",
    "POST /api/v1/staging/rows/{row_id}:reopen",
    "POST /api/v1/staging/rows:skip",
    "POST /api/v1/staging:confirm",
    "POST /api/v1/subcategories/{subcategory_id}:merge",
    "POST /api/v1/tags",
    "POST /api/v1/transactions",
    "POST /api/v1/transactions/{txn_id}/links",
    "POST /api/v1/transactions:bulk-update",
    "PUT /api/v1/transactions/{txn_id}/allocations",
})

# These answer 204. The document said 200, and removing that status fails the breaking-change
# check, so it stays until the major version changes. The 204 is documented beside it.
_STALE_200 = frozenset({"POST /api/v1/auth/logout", "POST /api/v1/auth/password"})


class _Schema(BaseModel):
    """The parts of a JSON schema this check reads."""

    ref: str | None = Field(default=None, alias="$ref")
    kind: str | None = Field(default=None, alias="type")
    enum: list[str | int] | None = None
    codes: list[str] | None = Field(default=None, alias="x-extensible-enum")
    const: str | int | bool | None = None
    properties: dict[str, "_Schema"] | None = None
    additional: "_Schema | bool | None" = Field(default=None, alias="additionalProperties")
    items: "_Schema | None" = None
    any_of: list["_Schema"] = Field(default_factory=list, alias="anyOf")
    one_of: list["_Schema"] = Field(default_factory=list, alias="oneOf")
    all_of: list["_Schema"] = Field(default_factory=list, alias="allOf")


class _Media(BaseModel):
    """One media type of a response."""

    schema_: _Schema | None = Field(default=None, alias="schema")


class _Response(BaseModel):
    """One response of an operation."""

    content: dict[str, _Media] = Field(default_factory=dict)


class _Operation(BaseModel):
    """One operation."""

    responses: dict[str, _Response]


class _Components(BaseModel):
    """The named schemas."""

    schemas: dict[str, _Schema]


class _Document(BaseModel):
    """The document, as far as this check reads it."""

    paths: dict[str, dict[str, _Operation]]
    components: _Components


def _read() -> _Document:
    """Build the document and read it.

    Returns:
        The typed view of it.
    """
    return _Document.model_validate(build_document())


def _typed(schema: _Schema | None, named: dict[str, _Schema], seen: frozenset[str]) -> bool:
    """Return whether a schema says what every part of the value is."""
    if schema is None:
        return False
    if schema.ref is not None:
        name = schema.ref.rsplit("/", 1)[-1]
        return name in seen or _typed(named.get(name), named, seen | {name})
    branches = schema.any_of + schema.one_of + schema.all_of
    if branches:
        return all(_typed(branch, named, seen) for branch in branches)
    return _plain(schema, named, seen)


def _plain(schema: _Schema, named: dict[str, _Schema], seen: frozenset[str]) -> bool:
    """Judge a schema that has no reference and no branches.

    Returns:
        Whether it is typed all the way down.
    """
    if schema.kind == "array":
        return _typed(schema.items, named, seen)
    if schema.kind == "object" or schema.properties is not None:
        return _object(schema, named, seen)
    return schema.kind is not None or schema.enum is not None or schema.const is not None


def _object(schema: _Schema, named: dict[str, _Schema], seen: frozenset[str]) -> bool:
    """Judge an object: named properties, or a map whose values are typed.

    Returns:
        Whether every value is typed.
    """
    if schema.properties is not None:
        return all(_typed(value, named, seen) for value in schema.properties.values())
    return isinstance(schema.additional, _Schema) and _typed(schema.additional, named, seen)


def _operations(document: _Document) -> Iterator[tuple[str, _Operation]]:
    """List the operations.

    Yields:
        `METHOD path` and the operation.
    """
    for path, methods in document.paths.items():
        for method, operation in methods.items():
            yield f"{method.upper()} {path}", operation


def _untyped(document: _Document) -> set[str]:
    """Return the operations with a success body whose shape is not declared."""
    named = document.components.schemas
    return {
        name
        for name, operation in _operations(document)
        for status, response in operation.responses.items()
        if status.startswith("2")
        for media in response.content.values()
        if not _typed(media.schema_, named, frozenset())
    }


def test_only_the_listed_operations_are_untyped() -> None:
    """A new route declares its answer, and a typed one leaves the list."""
    found = _untyped(_read())
    assert sorted(found - _UNTYPED - _STALE_200) == []
    assert sorted(_UNTYPED - found) == []


def test_the_old_success_status_is_documented_beside_the_real_one() -> None:
    """`204` is what the route sends."""
    operations = dict(_operations(_read()))
    for name in _STALE_200:
        assert sorted(operations[name].responses) == ["200", "204", "422", "default"] or sorted(
            operations[name].responses
        ) == ["200", "204", "default"]
        assert operations[name].responses["204"].content == {}


def test_every_operation_documents_the_problem() -> None:
    """A refusal has one shape, also for a body that is not valid."""
    document = _read()
    for name, operation in _operations(document):
        media = operation.responses["default"].content["application/problem+json"]
        assert media.schema_ is not None, name
        assert media.schema_.ref == "#/components/schemas/Problem", name
        invalid = operation.responses.get("422")
        assert invalid is None or list(invalid.content) == ["application/problem+json"], name
    assert "HTTPValidationError" not in document.components.schemas


def test_the_problem_lists_its_codes_and_can_grow() -> None:
    """A closed enum would make every new code a breaking change."""
    code = (_read().components.schemas["Problem"].properties or {})["code"]
    assert code.codes == [item.value for item in ErrorCode]
    assert code.kind == "string"
    assert code.enum is None


def test_the_check_rejects_shapes_that_say_nothing() -> None:
    """An empty schema and a bare object are not types."""

    def judged(raw: str) -> bool:
        return _typed(_Schema.model_validate_json(raw), {}, frozenset())

    assert not judged("{}")
    assert not judged('{"type": "object"}')
    assert not judged('{"type": "object", "additionalProperties": true}')
    assert not judged('{"type": "array"}')
    assert not judged('{"anyOf": [{"type": "string"}, {}]}')
    assert judged('{"type": "object", "additionalProperties": {"type": "string"}}')
    assert judged('{"anyOf": [{"type": "string"}, {"type": "null"}]}')
