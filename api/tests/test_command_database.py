"""`db upgrade` and `db check` on a database of their own, and the settings they need."""

import runpy
import sys
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import pytest
from pydantic import ValidationError

from command_probe import loaded_after
from command_support import empty_database, fresh_database
from moneta.entry import main
from moneta.settings import Settings

_ROOT = Path(__file__).resolve().parents[2]
__all__ = ["empty_database", "fresh_database"]


def test_the_database_url_has_no_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """A missing URL is refused, and no local database is used in its place."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError, match="DATABASE_URL"):
        Settings()


@pytest.mark.parametrize(
    "words",
    [(), ("other",), ("db",), ("db", "drop"), ("db", "check", "now"), ("user",), ("serve", "x")],
)
def test_bad_usage_returns_2(words: tuple[str, ...]) -> None:
    """A command that does not exist runs nothing."""
    assert main(words) == 2


@pytest.mark.parametrize(
    ("url", "status"),
    [
        (None, 3),
        ("not a url", 3),
        ("postgresql+psycopg://moneta:moneta@127.0.0.1:1/moneta", 5),
    ],
)
def test_a_missing_or_unreachable_database(
    url: str | None, status: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No URL is a configuration error. A server that does not answer is unavailable."""
    if url is None:
        monkeypatch.delenv("DATABASE_URL", raising=False)
    else:
        monkeypatch.setenv("DATABASE_URL", url)
    assert main(("db", "check")) == status
    assert main(("db", "upgrade")) == status


@pytest.mark.parametrize("words", [("worker", "--check"), ("parity-report",), ()])
def test_a_light_command_loads_no_model_and_no_api(words: tuple[str, ...]) -> None:
    """The health check runs every 30 seconds, so it must start quickly."""
    with ProcessPoolExecutor(1, mp_context=get_context("spawn")) as pool:
        assert pool.submit(loaded_after, words).result(60) == []


def test_a_parser_process_does_not_load_the_application(monkeypatch: pytest.MonkeyPatch) -> None:
    """A spawned parser runs the entry file again, under another name."""
    for name in ("moneta.entry", "moneta.app"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setattr(sys, "argv", ["moneta", "bogus"])
    runpy.run_path(str(_ROOT / "docker" / "moneta"), run_name="__mp_main__")
    assert "moneta.entry" not in sys.modules
    assert "moneta.app" not in sys.modules
