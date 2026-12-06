"""The exported OpenAPI document matches the application."""

import json
from pathlib import Path

from openapi_spec_validator import validate

from moneta.openapi_doc import build_document

_ROOT = Path(__file__).resolve().parents[2]


def test_the_committed_document_matches_the_app() -> None:
    """Regenerating the document changes nothing, and the document is OpenAPI 3.1."""
    document = build_document()
    text = json.dumps(document, indent=2) + "\n"
    validate(document)
    assert text == (_ROOT / "openapi.json").read_text(encoding="utf-8")
    assert '"openapi": "3.1.0"' in text
    assert '"/api/v1/members"' in text
    assert '"/api/v1/auth/login"' in text
