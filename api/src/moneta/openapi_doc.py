"""OpenAPI document for the current routes."""

from typing import cast

from moneta.app import create_app
from moneta.settings import Settings


def build_document() -> dict[str, object]:
    """Return the OpenAPI 3.1 document. It does not open a database.

    Returns:
        The document FastAPI builds from the registered routes.
    """
    return cast("dict[str, object]", create_app(Settings()).openapi())
