"""Types for the xlrd reader."""

from datetime import datetime

class XLRDError(Exception):
    """The bytes are not a workbook."""

class XLDateError(Exception):
    """A serial is not a calendar day."""

class Sheet:
    """One worksheet."""

    nrows: int
    ncols: int

    def cell_value(self, row: int, col: int) -> object:
        """Return one cell value."""

    def cell_type(self, row: int, col: int) -> int:
        """Return one cell type code."""

class Book:
    """One workbook."""

    datemode: int

    def sheets(self) -> list[Sheet]:
        """Return the sheets."""

XL_CELL_EMPTY: int
XL_CELL_TEXT: int
XL_CELL_NUMBER: int
XL_CELL_DATE: int
XL_CELL_BOOLEAN: int
XL_CELL_ERROR: int
XL_CELL_BLANK: int

def open_workbook(file_contents: bytes) -> Book:
    """Open a workbook from bytes."""

def xldate_as_datetime(value: object, datemode: int) -> datetime:
    """Convert a serial to a datetime."""

class xldate:
    """Date helpers."""

    @staticmethod
    def xldate_from_date_tuple(date_tuple: tuple[int, int, int], datemode: int) -> float:
        """Convert a calendar day to a serial."""
