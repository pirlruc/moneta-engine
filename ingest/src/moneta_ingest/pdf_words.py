"""Word positions from a PDF. The account hint is not logged."""

from collections.abc import Mapping
from dataclasses import dataclass
from io import BytesIO
from typing import NoReturn, TypeGuard

import pdfplumber
from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfplumber.utils.exceptions import PdfminerException

from moneta_ingest.errors import ParseError


@dataclass(frozen=True)
class Glyph:
    """One word and where it was drawn."""

    page: int
    text: str
    x0: float
    top: float


@dataclass(frozen=True)
class WordDocument:
    """Pages and words. An empty word list is a PDF with no text layer."""

    pages: int
    words: tuple[Glyph, ...]


def read_document(data: bytes) -> WordDocument:
    """Read word positions. Nothing is written to disk.

    Returns:
        The page count and the words.
    """
    try:
        return _collect(data)
    except PdfminerException as exc:
        _raise_open(exc)


def _raise_open(exc: PdfminerException) -> NoReturn:
    """Map an open failure to a parse code.

    Raises:
        ParseError: Encrypted files and unreadable files use different codes.
    """
    if isinstance(exc.__context__, PDFPasswordIncorrect):
        raise ParseError("encrypted_pdf") from None
    raise ParseError("layout_unrecognized") from None


def _collect(data: bytes) -> WordDocument:
    """Open a PDF and copy its words into glyphs.

    Returns:
        The page count and the words.
    """
    document = pdfplumber.open(BytesIO(data))
    words: list[Glyph] = []
    with document:
        for index, page in enumerate(document.pages, start=1):
            for word in page.extract_words():
                glyph = _glyph(index, word)
                if glyph is not None:
                    words.append(glyph)
        return WordDocument(len(document.pages), tuple(words))


def _glyph(page: int, word: Mapping[str, object]) -> Glyph | None:
    """Copy one word when its fields have the expected types.

    Returns:
        The glyph, or None when a field is missing or has another type.
    """
    text = word.get("text")
    x0 = word.get("x0")
    top = word.get("top")
    if not isinstance(text, str) or text.strip() == "":
        return None
    if not _number(x0) or not _number(top):
        return None
    return Glyph(page, text, float(x0), float(top))


def _number(value: object) -> TypeGuard[int | float]:
    """Return whether a value is a real number.

    Returns:
        True for int and float, false for bool and other types.
    """
    return not isinstance(value, bool) and isinstance(value, (int, float))
