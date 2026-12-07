"""Types for the in-memory classifier. The fitted model is not serialized."""

from collections.abc import Sequence

class LogisticRegression:
    """One classification head."""

    classes_: Sequence[str]

    def __init__(
        self,
        *,
        solver: str = "lbfgs",
        C: float = 1.0,
        max_iter: int = 100,
        class_weight: str | None = None,
        random_state: int | None = None,
    ) -> None:
        """Store the solver settings."""

    def fit(
        self,
        x: object,
        y: Sequence[str],
        sample_weight: Sequence[float] | None = None,
    ) -> LogisticRegression:
        """Fit on a matrix this process already built."""

    def predict_proba(self, x: object) -> Sequence[Sequence[float]]:
        """Return one probability per class for each row."""
