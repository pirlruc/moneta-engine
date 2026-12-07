"""Word and character n-gram vectors."""

class TfidfVectorizer:
    """TF-IDF over one text column."""

    def __init__(
        self,
        *,
        analyzer: str = "word",
        ngram_range: tuple[int, int] = (1, 1),
        min_df: int = 1,
        sublinear_tf: bool = False,
    ) -> None:
        """Store the vectorizer settings."""
