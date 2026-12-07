"""Signature sniffing."""

import io
import zipfile

import pytest

from moneta_ingest.errors import ParseError
from moneta_ingest.sniff import FileKind, member_names, sniff


def _zip(members: list[tuple[str, bytes]]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, payload in members:
            archive.writestr(name, payload)
    return buffer.getvalue()


def _xlsx() -> bytes:
    return _zip([("[Content_Types].xml", b"<t/>"), ("xl/workbook.xml", b"<w/>")])


def test_pdf_and_ole_signatures() -> None:
    """PDF and OLE2 are recognized from their first bytes."""
    assert sniff(b"%PDF-1.7\n") is FileKind.PDF
    ole = bytes.fromhex("D0CF11E0A1B11AE1") + b"rest"
    assert sniff(ole) is FileKind.XLS


def test_xlsx_requires_workbook_xml() -> None:
    """An xlsx needs the content types and the workbook part."""
    assert sniff(_xlsx()) is FileKind.XLSX
    only_types = _zip([("[Content_Types].xml", b"<t/>")])
    binary = _zip([("xl/workbook.bin", b"bin")])
    with pytest.raises(ParseError) as missing:
        sniff(only_types)
    with pytest.raises(ParseError) as workbook:
        sniff(binary)
    assert missing.value.code == "unsupported_type"
    assert workbook.value.code == "unsupported_type"


def test_broken_zip_is_unsupported() -> None:
    """A zip signature that is not a zip is unsupported."""
    with pytest.raises(ParseError) as caught:
        sniff(b"PK\x03\x04not-a-zip")
    assert caught.value.code == "unsupported_type"


def test_too_many_zip_members() -> None:
    """More than 200 zip members is too large."""
    members = [(f"xl/sheet{index}.xml", b"a") for index in range(201)]
    with pytest.raises(ParseError) as caught:
        sniff(_zip(members))
    assert caught.value.code == "too_large"


def test_uncompressed_cap() -> None:
    """The uncompressed sizes are capped without reading the bodies."""
    workbook = zipfile.ZipInfo("xl/workbook.xml")
    workbook.file_size = 40
    types = zipfile.ZipInfo("[Content_Types].xml")
    types.file_size = 20
    with pytest.raises(ParseError) as caught:
        member_names([workbook, types], max_members=10, max_uncompressed=50)
    assert caught.value.code == "too_large"


def test_member_count_cap() -> None:
    """The member cap is applied before the sizes."""
    first = zipfile.ZipInfo("a")
    second = zipfile.ZipInfo("b")
    with pytest.raises(ParseError) as caught:
        member_names([first, second], max_members=1, max_uncompressed=100)
    assert caught.value.code == "too_large"
