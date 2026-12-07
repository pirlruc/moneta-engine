"""Types for the xlwt writer."""

from typing import BinaryIO

class Worksheet:
    """One sheet."""

    def write(self, row: int, col: int, label: object) -> None:
        """Write one cell."""

class Workbook:
    """One workbook."""

    def add_sheet(self, sheetname: str) -> Worksheet:
        """Add a sheet."""

    def save(self, stream: BinaryIO) -> None:
        """Write the OLE2 bytes."""
