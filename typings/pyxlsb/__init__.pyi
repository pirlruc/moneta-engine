"""Types for the binary workbook reader."""

from collections.abc import Iterator
from typing import BinaryIO

class Cell:
    """One binary cell."""

    v: object

class Worksheet:
    """One binary sheet."""

    def rows(self) -> Iterator[list[Cell]]:
        """Yield rows."""

    def close(self) -> None:
        """Release the sheet."""

class Workbook:
    """A binary workbook."""

    sheets: list[str]

    def get_sheet(self, idx: str) -> Worksheet:
        """Open one sheet."""

    def close(self) -> None:
        """Release the workbook."""

def open_workbook(name: BinaryIO) -> Workbook:
    """Open a binary workbook from bytes."""
