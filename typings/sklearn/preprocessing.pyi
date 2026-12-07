"""Category columns."""

class OneHotEncoder:
    """One column per observed category."""

    def __init__(self, *, handle_unknown: str = "error") -> None:
        """Store how unknown categories are handled."""
