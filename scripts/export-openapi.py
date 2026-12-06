#!/usr/bin/env python3
"""Write the OpenAPI 3.1 document for this API."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from moneta.openapi_doc import build_document


def main() -> None:
    """Write the document to the given path, or to openapi.json.

    Returns:
        None.
    """
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "openapi.json")
    text = json.dumps(build_document(), indent=2) + "\n"
    target.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
