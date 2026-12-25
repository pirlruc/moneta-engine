"""One table holds every problem code. Source that raises another, or an unused entry, fails."""

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

from moneta.errors import ERRORS, ErrorCode, problem, title_of

_ROOT = Path(__file__).resolve().parents[2]
_TABLE = _ROOT / "api/src/moneta/errors.py"
_TREES = ("api/src", "ingest/src", "contracts/src", "classify/src")
# Where the code is among the arguments of each call that raises one.
_RAISES = {"problem": 0, "title_of": 0, "Refused": 0, "ParseError": 0, "Outcome": 1, "Verdict": 1}
_RAISES |= {"_plain": 1}
_WITH_STATUS = frozenset({"Outcome", "Verdict", "_plain"})


def _nodes() -> Iterator[ast.AST]:
    """Walk every module that can raise a code, the table left out.

    Yields:
        Each syntax node.
    """
    for tree in _TREES:
        for path in sorted((_ROOT / tree).rglob("*.py")):
            if path != _TABLE:
                yield from ast.walk(ast.parse(path.read_text(encoding="utf-8")))


def _raised() -> Iterator[tuple[str, int | None, str]]:
    """Find each call that names a code as a literal.

    Yields:
        The call name, the status it states, and the code.
    """
    for node in _nodes():
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            found = _literal(node, _RAISES.get(node.func.id))
            if found is not None:
                yield node.func.id, _status(node), found


def _literal(node: ast.Call, position: int | None) -> str | None:
    """Return the text of one argument when it is a literal."""
    if position is None or len(node.args) <= position:
        return None
    argument = node.args[position]
    if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
        return argument.value
    return None


def _status(node: ast.Call) -> int | None:
    """Return the status a call states first, or None."""
    first = node.args[0]
    if isinstance(first, ast.Constant) and isinstance(first.value, int):
        return first.value
    return None


def test_every_raised_code_is_in_the_table_with_that_status() -> None:
    """A route or a service cannot answer with a code the document does not list."""
    calls = list(_raised())
    assert len(calls) > 100
    assert sorted({code for _name, _status_code, code in calls} - set(ErrorCode)) == []
    wrong = {
        (code, status)
        for name, status, code in calls
        if name in _WITH_STATUS and code in set(ErrorCode) and status != ERRORS[ErrorCode(code)][0]
    }
    assert wrong == set()


def _parser_codes() -> set[str]:
    """Return the codes the parsers may raise, from the list in their source."""
    source = (_ROOT / "ingest/src/moneta_ingest/errors.py").read_text(encoding="utf-8")
    assigned = [node for node in ast.parse(source).body if isinstance(node, ast.Assign)]
    listed = next(node for node in assigned if ast.unparse(node.targets[0]) == "_CODES")
    words = [node.value for node in ast.walk(listed) if isinstance(node, ast.Constant)]
    return {word for word in words if isinstance(word, str)}


def test_every_parser_code_is_in_the_table() -> None:
    """The route passes the parser's code on as the problem code."""
    codes = _parser_codes()
    assert "timeout" in codes
    assert sorted(codes - set(ErrorCode)) == []


def test_every_code_in_the_table_is_raised() -> None:
    """An entry nothing can raise is removed."""
    literals = {
        node.value
        for node in _nodes()
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    assert sorted(set(ErrorCode) - literals) == []
    assert set(ERRORS) == set(ErrorCode)


def test_an_unknown_code_is_a_programming_error() -> None:
    """It is not answered with an invented title."""
    with pytest.raises(ValueError, match="invented"):
        problem("invented")
    assert title_of("conflict", "rule") != title_of("conflict")
    assert title_of("not_found", "rule") == title_of("not_found")
