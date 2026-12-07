"""Fold text so a comparison ignores case and accents."""

import unicodedata


def fold_label(text: str) -> str:
    """Fold a label or a rule value for comparison.

    Returns:
        The folded text.
    """
    folded = unicodedata.normalize("NFKD", text).replace("\xa0", " ")
    stripped = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return " ".join(stripped.casefold().split())
