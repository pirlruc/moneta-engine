"""Types for the xlsx reader and the synthetic writer."""

from collections.abc import Iterator, Sequence
from typing import BinaryIO

class Workbook:
    """A workbook."""

    worksheets: list[Worksheet]
    active: Worksheet

    def save(self, filename: BinaryIO) -> None:
        """Write the workbook."""

    def close(self) -> None:
        """Release the file."""

    def create_sheet(self, title: str) -> Worksheet:
        """Add a sheet."""

class Worksheet:
    """One sheet."""

    title: str

    def iter_rows(self, values_only: bool = ...) -> Iterator[tuple[object, ...]]:
        """Yield rows of values."""

    def cell(self, row: int, column: int, value: object = ...) -> Cell:
        """Write one cell."""

class Cell:
    """One cell."""

    value: object

def load_workbook(
    filename: BinaryIO,
    *,
    read_only: bool = ...,
    data_only: bool = ...,
) -> Workbook:
    """Open a workbook from bytes."""
