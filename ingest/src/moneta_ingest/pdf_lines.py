"""Group PDF words into lines. Columns come from the header positions."""

from collections.abc import Sequence
from dataclasses import dataclass

from moneta_ingest.pdf_words import Glyph


@dataclass(frozen=True)
class TextLine:
    """Words that share a page and a vertical position."""

    words: tuple[Glyph, ...]

    def text(self) -> str:
        """Join the words in horizontal order.

        Returns:
            The line text.
        """
        ordered = sorted(self.words, key=lambda word: word.x0)
        return " ".join(word.text for word in ordered)


def group_lines(words: Sequence[Glyph]) -> list[TextLine]:
    """Group words that sit on the same drawn line.

    Returns:
        Lines in reading order.
    """
    ordered = sorted(words, key=lambda word: (word.page, word.top, word.x0))
    lines: list[TextLine] = []
    current: list[Glyph] = []
    anchor: tuple[int, float] | None = None
    for word in ordered:
        if anchor is None or word.page != anchor[0] or abs(word.top - anchor[1]) > 2:
            _flush(lines, current)
            current = []
            anchor = (word.page, word.top)
        current.append(word)
    _flush(lines, current)
    return lines


def _flush(lines: list[TextLine], current: list[Glyph]) -> None:
    """Append a finished line."""
    if current:
        lines.append(TextLine(tuple(current)))
