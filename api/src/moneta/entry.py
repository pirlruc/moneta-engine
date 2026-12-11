"""Process entry for the image. `serve` listens. It does not register a line."""

from collections.abc import Callable, Sequence

import uvicorn

from moneta.app import create_app
from moneta.settings import Settings, load_settings

_PORT = 8080

Launch = Callable[..., object]


def main(argv: Sequence[str]) -> int:
    """Start the HTTP service.

    Returns:
        Zero after serve returns. 2 for any other command.
    """
    if tuple(argv) == ("serve",):
        return run_server(load_settings())
    return 2


def run_server(settings: Settings, launch: Launch | None = None) -> int:
    """Bind the API. The database opens when the server starts.

    Returns:
        Zero when the server returns.
    """
    start = uvicorn.run if launch is None else launch
    start(create_app(settings), host=settings.bind_host, port=_PORT)
    return 0
