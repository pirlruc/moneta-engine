"""RE2 accepts a pattern or names the JSON Pointer."""

import pytest
import re2

from moneta_classify.rule_regex import _bytes_text, _detail, compile_regex
from moneta_contracts.errors import ContractInvalid


def test_a_pattern_is_searched_unanchored() -> None:
    """A pattern matches inside a description, and anchors only when written."""
    found = compile_regex("LOJA", "/match/all/0/value")
    anchored = compile_regex("^LOJA$", "/match/all/0/value")
    assert found.found_in("COMPRA LOJA TESTE")
    assert not found.found_in("OUTRA")
    assert not anchored.found_in("COMPRA LOJA TESTE")
    assert anchored.found_in("LOJA")


def test_a_nested_repetition_finishes() -> None:
    """A nested repetition is linear and does not match a string of a's."""
    compiled = compile_regex("(a+)+b", "/value")
    assert not compiled.found_in("a" * 30)


def test_a_message_is_text() -> None:
    """A bytes repr is decoded, and other text is kept."""
    assert _detail(re2.error()) == "invalid pattern"
    assert _detail(re2.error("missing )")) == "missing )"
    assert _detail(re2.error(b"missing ': (")) == "missing ': ("
    assert _detail(re2.error(b"caf\xc3\xa9")) == "café"
    assert _detail(re2.error("bork")) == "bork"
    assert _bytes_text("b'") is None
    assert _bytes_text("b'\\u0100'") is None


def test_an_invalid_pattern_names_the_pointer(capsys: pytest.CaptureFixture[str]) -> None:
    """RE2's message is the contract error, and the pattern stays out of the log."""
    with pytest.raises(ContractInvalid) as caught:
        compile_regex("(", "/match/any/0/value")
    error = caught.value.errors[0]
    assert error.code == "invalid_regex"
    assert error.pointer == "/match/any/0/value"
    assert "missing" in error.message
    assert not error.message.startswith("b'")
    assert "Error parsing" not in capsys.readouterr().err
