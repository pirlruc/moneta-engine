"""Types for the RE2 bindings. Patterns are searched, not anchored."""

class error(Exception):
    """RE2 rejected a pattern."""

class Options:
    """Compile limits."""

    max_mem: int
    log_errors: bool

    def __init__(self) -> None:
        """Start from RE2's defaults."""

class Pattern:
    """One compiled pattern."""

    def search(self, text: str) -> object | None:
        """Return a match when the pattern occurs in the text."""

def compile(pattern: str, options: Options | None = None) -> Pattern:
    """Compile one pattern."""
