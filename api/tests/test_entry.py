"""The image entry point binds the configured host and refuses other commands."""

from pytest import MonkeyPatch

from moneta.entry import main, run_server
from moneta.settings import Settings


def test_serve_binds_the_configured_host() -> None:
    """The server uses the settings host and the image port."""
    seen: dict[str, object] = {}

    def launch(app: object, host: str, port: int) -> None:
        seen["app"] = app
        seen["host"] = host
        seen["port"] = port

    code = run_server(Settings(bind_host="127.0.0.1"), launch)
    assert code == 0
    assert seen["host"] == "127.0.0.1"
    assert seen["port"] == 8080
    assert seen["app"] is not None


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
