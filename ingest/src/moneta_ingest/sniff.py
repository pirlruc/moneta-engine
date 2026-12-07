"""File type detection from bytes. Names and content types are ignored."""

import io
import zipfile
from collections.abc import Sequence
from enum import StrEnum

from moneta_ingest.errors import ParseError

MAX_UPLOAD_BYTES = 10_485_760
MAX_ZIP_MEMBERS = 200
MAX_UNCOMPRESSED = 50 * 1024 * 1024
_OLE = bytes.fromhex("D0CF11E0A1B11AE1")
_DELIMITERS = (";", ",", "\t")


class FileKind(StrEnum):
    """An upload the HTTP API is allowed to accept."""

    PDF = "pdf"
    XLS = "xls"
    XLSX = "xlsx"
    CSV = "csv"


def sniff(data: bytes) -> FileKind:
    """Return the kind of an upload.

    Returns:
        The detected kind.

    Raises:
        ParseError: The bytes are too large or not an allowed kind.
    """
    if len(data) > MAX_UPLOAD_BYTES:
        raise ParseError("too_large")
    if data.startswith(b"%PDF-"):
        return FileKind.PDF
    if data.startswith(_OLE):
        return FileKind.XLS
    if data.startswith(b"PK\x03\x04"):
        return _zip_kind(data)
    return _csv_kind(data)


def _zip_kind(data: bytes) -> FileKind:
    names = _zip_names(data)
    content_types = "[Content_Types].xml" in names
    workbook = "xl/workbook.xml" in names
    if content_types and workbook:
        return FileKind.XLSX
    raise ParseError("unsupported_type")


def _zip_names(data: bytes) -> set[str]:
    """List entries of an upload zip.

    Returns:
        The entry names.
    """
    return entry_names(data, max_members=MAX_ZIP_MEMBERS, max_uncompressed=MAX_UNCOMPRESSED)


def entry_names(data: bytes, *, max_members: int, max_uncompressed: int) -> set[str]:
    """List zip entries inside a size budget.

    Returns:
        The entry names.

    Raises:
        ParseError: The bytes are not a zip, or the archive is too large.
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, EOFError, OSError):
        raise ParseError("unsupported_type") from None
    with archive:
        return member_names(
            archive.infolist(),
            max_members=max_members,
            max_uncompressed=max_uncompressed,
        )


def member_names(
    members: Sequence[zipfile.ZipInfo],
    *,
    max_members: int,
    max_uncompressed: int,
) -> set[str]:
    """Collect entry names when the archive stays inside the zip budget.

    Returns:
        The entry names.

    Raises:
        ParseError: Too many entries, or the uncompressed size is over the cap.
    """
    if len(members) > max_members:
        raise ParseError("too_large")
    return _names_under(members, max_uncompressed)


def _names_under(members: Sequence[zipfile.ZipInfo], max_uncompressed: int) -> set[str]:
    total = 0
    names: set[str] = set()
    for member in members:
        total += member.file_size
        if total > max_uncompressed:
            raise ParseError("too_large")
        names.add(member.filename)
    return names


def _csv_kind(data: bytes) -> FileKind:
    if _csv_text(data) is None:
        raise ParseError("unsupported_type")
    return FileKind.CSV


def _csv_text(data: bytes) -> str | None:
    if b"\x00" in data:
        return None
    text = _decode(data)
    if text is None:
        return None
    lines = [line for line in text.splitlines() if line.strip()][:5]
    if lines and _delimited(lines):
        return text
    return None


def _decode(data: bytes) -> str | None:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return None


def _delimited(lines: list[str]) -> bool:
    checks = (all(line.count(delimiter) >= 1 for line in lines) for delimiter in _DELIMITERS)
    return any(checks)
