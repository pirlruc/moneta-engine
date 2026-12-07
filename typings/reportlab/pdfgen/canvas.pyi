"""Types for the reportlab canvas used to build synthetic statements."""

from typing import BinaryIO

class Canvas:
    """A PDF canvas."""

    def __init__(
        self,
        filename: BinaryIO,
        pagesize: tuple[float, float] | None = ...,
        encrypt: str | None = ...,
    ) -> None:
        """Create a canvas."""

    def setSubject(self, subject: str) -> None:
        """Set the document subject."""

    def setFont(self, psfontname: str, size: float) -> None:
        """Select a font."""

    def drawString(self, x: float, y: float, text: str) -> None:
        """Draw one string."""

    def save(self) -> None:
        """Write the PDF."""
