"""Text uploads and the random-bytes property."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from moneta_ingest.errors import ParseError
from moneta_ingest.sniff import FileKind, sniff
from moneta_ingest.upload import read_upload


def test_semicolon_csv() -> None:
    """A semicolon table is CSV."""
    assert sniff(b"date;amount\n2024-01-01;1,00\n") is FileKind.CSV


def test_comma_csv_with_bom() -> None:
    """A UTF-8 BOM does not hide a comma table."""
    assert sniff("data,valor\n1,2\n".encode("utf-8-sig")) is FileKind.CSV


def test_tab_csv() -> None:
    """A tab table is CSV."""
    assert sniff(b"data\tvalor\n1\t2\n") is FileKind.CSV


def test_cp1252_csv() -> None:
    """A cp1252 table is CSV when it is not UTF-8."""
    assert sniff(b"loja,valor\n" + bytes((0x80,)) + b",1\n") is FileKind.CSV


def test_empty_is_unsupported() -> None:
    """Empty bytes are not a table."""
    with pytest.raises(ParseError) as caught:
        sniff(b"")
    assert caught.value.code == "unsupported_type"


def test_prose_is_unsupported() -> None:
    """Prose without a delimiter is not a table."""
    with pytest.raises(ParseError) as caught:
        sniff(b"hello")
    assert caught.value.code == "unsupported_type"


def test_nul_is_unsupported() -> None:
    """A NUL byte is not text."""
    with pytest.raises(ParseError) as caught:
        sniff(b"a,b\x00c,d")
    assert caught.value.code == "unsupported_type"


def test_single_column_is_unsupported() -> None:
    """One column is not a table."""
    with pytest.raises(ParseError) as caught:
        sniff(b"only\nwords\n")
    assert caught.value.code == "unsupported_type"


def test_upload_cap() -> None:
    """More than 10 MiB is too large."""
    with pytest.raises(ParseError) as caught:
        sniff(b"a" * (10_485_760 + 1))
    assert caught.value.code == "too_large"


@given(st.binary(max_size=2048))
def test_random_bytes_raise_parse_error(data: bytes) -> None:
    """Random bytes raise a parse error and nothing else."""
    with pytest.raises(ParseError):
        read_upload(data)
