"""Read response documents with a declared shape, so that no value in them is untyped."""

from pydantic import TypeAdapter

_DOCUMENT: TypeAdapter[dict[str, object]] = TypeAdapter(dict[str, object])
_DOCUMENTS: TypeAdapter[list[dict[str, object]]] = TypeAdapter(list[dict[str, object]])


def document(text: str) -> dict[str, object]:
    """Read one JSON object.

    Returns:
        The object.
    """
    return _DOCUMENT.validate_json(text)


def nested(value: object) -> dict[str, object]:
    """Read an object found inside a document.

    Returns:
        The object.
    """
    return _DOCUMENT.validate_python(value)


def documents(value: object) -> list[dict[str, object]]:
    """Read a list of objects found inside a document.

    Returns:
        The objects.
    """
    return _DOCUMENTS.validate_python(value)
