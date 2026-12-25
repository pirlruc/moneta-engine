"""OpenAPI document for the current routes."""

from typing import cast

from moneta.app import create_app
from moneta.schemas.problem import Problem
from moneta.settings import Settings

_Object = dict[str, object]
_REFERENCE = "#/components/schemas/{model}"
# FastAPI's own shapes for a refused request. The application answers `Problem` instead.
_REPLACED = ("HTTPValidationError", "ValidationError")
# The document is built from the routes, and no connection is opened.
_UNUSED = "postgresql+psycopg://unused"


def build_document() -> _Object:
    """Return the OpenAPI 3.1 document. It does not open a database.

    Returns:
        The document FastAPI builds from the registered routes, with the problem answers.
    """
    document = cast("_Object", create_app(Settings(database_url=_UNUSED)).openapi())
    _add_problem(_child(_child(document, "components"), "schemas"))
    for path in _child(document, "paths"):
        methods = _child(_child(document, "paths"), path)
        for method in methods:
            _describe_problems(_child(_child(methods, method), "responses"))
    return document


def _child(parent: _Object, key: str) -> _Object:
    """Return the object under `key`, adding an empty one when there is none."""
    return cast("_Object", parent.setdefault(key, {}))


def _add_problem(schemas: _Object) -> None:
    """Add the problem schema and what it refers to, and drop FastAPI's error shapes."""
    schema = cast("_Object", Problem.model_json_schema(ref_template=_REFERENCE))
    schemas.update(_child(schema, "$defs"))
    del schema["$defs"]
    schemas["Problem"] = schema
    for name in _REPLACED:
        schemas.pop(name, None)


def _problem_response(description: str) -> _Object:
    """Return one response that carries a problem."""
    reference: _Object = {"schema": {"$ref": "#/components/schemas/Problem"}}
    return {"description": description, "content": {"application/problem+json": reference}}


def _describe_problems(responses: _Object) -> None:
    """Every operation can refuse, and a refused request is a problem too."""
    if "422" in responses:
        responses["422"] = _problem_response("The request was refused.")
    responses["default"] = _problem_response("A problem, named by its `code`.")
