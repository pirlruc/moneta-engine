"""The only calls into the untyped workbook libraries."""

import zipfile
from datetime import date, datetime

import xlrd
import xlwt


def read_workbook(data: bytes) -> xlrd.Book | None:
    """Open a workbook, or return None when the bytes are not one.

    Returns:
        The workbook, or None.
    """
    try:
        return xlrd.open_workbook(file_contents=data)
    except (xlrd.XLRDError, TypeError, OSError, zipfile.BadZipFile):
        return None


def excel_day(value: object, datemode: int) -> date | None:
    """Convert an Excel date serial to a calendar day.

    Returns:
        The day, or None when the serial is not a date.
    """
    try:
        converted = xlrd.xldate_as_datetime(value, datemode)
    except xlrd.XLDateError:
        return None
    if not isinstance(converted, datetime):
        return None
    return converted.date()


def new_workbook() -> xlwt.Workbook:
    """Create an empty workbook.

    Returns:
        The workbook.
    """
    return xlwt.Workbook()


def date_serial(year: int, month: int, day: int) -> float:
    """Return an Excel serial for one calendar day.

    Returns:
        The serial.
    """
    return xlrd.xldate.xldate_from_date_tuple((year, month, day), 0)
