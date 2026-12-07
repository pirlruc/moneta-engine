"""Column transformer stub for the in-memory model."""

class ColumnTransformer:
    """Applies one transformer per column."""

    def __init__(self, transformers: list[tuple[str, object, int | list[int]]]) -> None:
        """Store the column plan."""

    def fit_transform(self, x: list[list[str]]) -> object:
        """Fit and return the matrix."""

    def transform(self, x: list[list[str]]) -> object:
        """Return the matrix for rows the caller already fitted on."""
