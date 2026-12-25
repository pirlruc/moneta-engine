"""The image entry point binds the configured host and refuses other commands."""

import runpy
import sys
from pathlib import Path

import pytest
from pytest import MonkeyPatch

from moneta.entry import main, run_server
from moneta.settings import Settings

_SCRIPT = Path(__file__).resolve().parents[2] / "docker" / "moneta"


def test_serve_binds_the_configured_host() -> None:
    """The server uses the settings host and the image port."""
    seen: dict[str, object] = {}

    def launch(app: object, host: str, port: int, **_options: object) -> None:
        seen["app"] = app
        seen["host"] = host
        seen["port"] = port

    code = run_server(Settings(bind_host="127.0.0.1"), launch)
    assert code == 0
    assert seen["host"] == "127.0.0.1"
    assert seen["port"] == 8080
    assert seen["app"] is not None


def test_serve_leaves_the_address_and_the_log_to_the_application() -> None:
    """No rewriting of the client address, no server name, and no log of query strings."""
    seen: dict[str, object] = {}

    def launch(_app: object, **options: object) -> None:
        seen.update(options)

    run_server(Settings(bind_host="127.0.0.1"), launch)
    assert seen["proxy_headers"] is False
    assert seen["access_log"] is False
    assert seen["server_header"] is False


def test_serve_reads_settings(monkeypatch: MonkeyPatch) -> None:
    """`serve` passes the loaded settings to the binder."""

    def run(settings: Settings) -> int:
        assert settings.bind_host == "127.0.0.1"
        return 0

    monkeypatch.setattr("moneta.entry.run_server", run)
    monkeypatch.setenv("MONETA_BIND_HOST", "127.0.0.1")
    assert main(("serve",)) == 0


def test_another_command_is_refused() -> None:
    """Only serve is this entry point. The worker stays on the library CLI."""
    assert main(("worker",)) == 2
    assert main(()) == 2


def test_the_image_script_is_safe_to_import_again(monkeypatch: MonkeyPatch) -> None:
    """A parser process runs the script again: it must not serve, and must not load the app."""
    for name in ("moneta.entry", "moneta.app"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setattr(sys, "argv", ["moneta", "bogus"])
    runpy.run_path(str(_SCRIPT), run_name="__mp_main__")
    assert "moneta.entry" not in sys.modules
    assert "moneta.app" not in sys.modules


def test_the_image_script_still_runs_the_command(monkeypatch: MonkeyPatch) -> None:
    """Run as a program, the script passes its arguments to the entry point."""
    monkeypatch.setattr(sys, "argv", ["moneta", "bogus"])
    with pytest.raises(SystemExit) as caught:
        runpy.run_path(str(_SCRIPT), run_name="__main__")
    assert caught.value.code == 2
