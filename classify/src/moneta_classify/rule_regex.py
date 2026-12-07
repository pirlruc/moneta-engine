"""Compile a user pattern with RE2. An invalid pattern is a contract error."""

from __future__ import annotations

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
    if not exc.args:
        return "invalid pattern"
    raw = exc.args[0]
    if isinstance(raw, bytes):
        return raw.decode("utf-8", "replace")
    if isinstance(raw, str):
        return raw
    return "invalid pattern"
