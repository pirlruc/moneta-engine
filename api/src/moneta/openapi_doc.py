"""OpenAPI document for the current routes."""

from typing import cast

from moneta.app import create_app
from moneta.settings import Settings

# The document is built from the routes, and no connection is opened.
_UNUSED = "postgresql+psycopg://unused"


def build_document() -> dict[str, object]:
    """Return the OpenAPI 3.1 document. It does not open a database.

    Returns:
        The document FastAPI builds from the registered routes.
    """
    return cast("dict[str, object]", create_app(Settings(database_url=_UNUSED)).openapi())
