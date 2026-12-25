"""The file that says the worker loop is alive. It needs no database and no secret."""

import tempfile
import time
from pathlib import Path

PATH = Path(tempfile.gettempdir()) / "moneta-worker-alive"
_FRESH = 90.0


def touch(path: Path = PATH) -> None:
    """Record that the worker is alive now."""
    path.touch()


def alive(path: Path = PATH) -> bool:
    """Return whether the file was touched in the last 90 seconds.

    Args:
        path: The health file.

    Returns:
        False when the file is older or missing.
    """
    try:
        touched = path.stat().st_mtime
    except FileNotFoundError:
        return False
    return time.time() - touched < _FRESH
