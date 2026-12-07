"""Compile a user pattern with RE2. An invalid pattern is a contract error."""

from __future__ import annotations

import codecs

import re2

from moneta_contracts.errors import ContractInvalid, FieldError

_MAX_MEM = 1 << 20


class CompiledRegex:
    """An unanchored search. It does not register a line."""

    def __init__(self, pattern: re2.Pattern) -> None:
        self._pattern = pattern

    def found_in(self, text: str) -> bool:
        """Return whether the pattern occurs anywhere in the text.

        Returns:
            True when RE2 finds the pattern. The match is not anchored.
        """
        return self._pattern.search(text) is not None


def compile_regex(pattern: str, pointer: str) -> CompiledRegex:
    """Compile one pattern. Length is checked by the contract, not here.

    Returns:
        The compiled search.

    Raises:
        ContractInvalid: RE2 rejected the pattern. The pointer is the caller's.
    """
    try:
        compiled = re2.compile(pattern, _options())
    except re2.error as exc:
        message = _detail(exc)
        error = FieldError(pointer=pointer, code="invalid_regex", message=message)
        raise ContractInvalid([error]) from exc
    return CompiledRegex(compiled)


def _options() -> re2.Options:
    """Limit memory and keep the pattern out of the process log.

    Returns:
        The options.
    """
    options = re2.Options()
    options.max_mem = _MAX_MEM
    options.log_errors = False
    return options


def _detail(exc: re2.error) -> str:
    """Return RE2's message as text.

    Returns:
        The decoded message, or a short fallback when RE2 gave none.
    """
    text = str(exc)
    decoded = _bytes_text(text)
    if decoded is not None:
        return decoded
    return text or "invalid pattern"


def _bytes_text(text: str) -> str | None:
    """Decode a bytes repr such as ``b'missing'``.

    Returns:
        The text, or None when `text` is not a bytes literal.
    """
    body = _body(text)
    if body is None:
        return None
    try:
        chars = codecs.decode(body, "unicode_escape")
        return chars.encode("latin-1").decode("utf-8", "replace")
    except UnicodeError:
        return None


def _body(text: str) -> str | None:
    """Return the inside of a bytes repr.

    Returns:
        The quoted body, or None when `text` is not quoted that way.
    """
    if len(text) < 3 or text[0] != "b":
        return None
    quote = text[1]
    if quote not in "'\"" or text[-1] != quote:
        return None
    return text[2:-1]
