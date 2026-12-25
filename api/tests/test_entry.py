"""The image entry point binds the configured host and refuses other commands."""

from auth_support import database_url
from moneta.entry import main, run_server
from moneta.settings import Settings


def test_serve_binds_the_configured_host() -> None:
    """The server uses the settings host and the image port."""
    seen: dict[str, object] = {}

    def launch(app: object, host: str, port: int) -> None:
        seen["app"] = app
        seen["host"] = host
        seen["port"] = port

    code = run_server(Settings(database_url=database_url(), bind_host="127.0.0.1"), launch)
    assert code == 0
    assert seen["host"] == "127.0.0.1"
    assert seen["port"] == 8080
    assert seen["app"] is not None


def test_another_command_is_refused() -> None:
    """An unknown word and no word at all run nothing."""
    assert main(("shell",)) == 2
    assert main(()) == 2
