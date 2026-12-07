"""Shared folding for header labels."""

import unicodedata


def fold_label(text: str) -> str:
    """Fold a title for a comparison that ignores case and accents.

    Returns:
        The folded title.
    """
    folded = unicodedata.normalize("NFKD", text).replace("\xa0", " ")
    stripped = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return " ".join(stripped.casefold().split())
