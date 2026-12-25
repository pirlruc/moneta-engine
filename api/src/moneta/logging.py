"""Structured events on stderr: one JSON object on one line, with named fields only.

A field that is not on the list is left out, so a message, a path, or a value from a request
cannot reach the log by accident.
"""

import json
import sys

_FIELDS = frozenset({"type", "route", "id", "kind", "code", "count"})


def log(event: str, **fields: str | int) -> None:
    """Write one event. Fields outside the allow-list are dropped."""
    record = {name: value for name, value in fields.items() if name in _FIELDS}
    sys.stderr.write(json.dumps({"event": event, **record}) + "\n")
    sys.stderr.flush()
