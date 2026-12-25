"""Process entry for the image. No command registers a line that a person did not confirm.

Each command is loaded when it is asked for, so `worker --check` starts without the model
libraries, and `parity-report` and `legacy-check` without a database.
"""

import sys
from collections.abc import Callable, Sequence
from importlib import import_module
from typing import Protocol, cast

import uvicorn
from sqlalchemy.exc import ArgumentError, OperationalError, SQLAlchemyError

from moneta.commands import CONFIGURATION, UNAVAILABLE, UNEXPECTED, USAGE, Refused
from moneta.settings import Settings

_PORT = 8080
_MODULES = {
    "serve": "serve",
    "worker": "worker",
    "db": "database",
    "user": "users",
    "migrate-legacy": "legacy",
    "parity-report": "parity",
    "legacy-check": "legacy_check",
}
_USAGE = """usage: moneta COMMAND
  serve
  worker [--check]
  db upgrade|check
  user create|disable|reset-password USERNAME
  migrate-legacy WORKBOOK [--apply --user NAME] [--cutoff DATE] [--member LABEL=NAME]
                 [--child CATEGORY] [--show-names]
  legacy-check WORKBOOK
  parity-report WORKBOOK"""

Launch = Callable[..., object]


class _Command(Protocol):
    """A module of `moneta.commands`."""

    def run(self, args: tuple[str, ...]) -> int:
        """Run the command with the words after its name."""


class _Application(Protocol):
    """The module that builds the HTTP application."""

    def create_app(self, settings: Settings) -> object:
        """Build the API."""


def main(argv: Sequence[str]) -> int:
    """Run one command.

    Returns:
        0 when done, 1 for an unexpected failure, 2 for bad usage, 3 for a missing or invalid
        setting, 4 when a named thing is missing or refused, 5 when the database is
        unavailable, and 6 when migrations are pending.
    """
    words = tuple(argv)
    if not words or words[0] not in _MODULES:
        return _say(USAGE, _USAGE)
    name, rest = _MODULES[words[0]], words[1:]
    if name == "worker" and rest[:1] == ("--check",):
        name, rest = "check", rest[1:]
    return _call(cast(_Command, import_module(f"moneta.commands.{name}")), rest)


def _call(command: _Command, args: tuple[str, ...]) -> int:
    """Run a command, and turn what stops it into an exit status.

    Returns:
        The exit status.
    """
    try:
        return command.run(args)
    except Refused as refusal:
        return _say(refusal.code, refusal.reason)
    except OperationalError:
        return _say(UNAVAILABLE, "database_unavailable")
    except ArgumentError:
        return _say(CONFIGURATION, "configuration_invalid DATABASE_URL")
    except SQLAlchemyError as error:
        # The message of a database error can hold the values of a statement.
        return _say(UNEXPECTED, f"database_error {type(error).__name__}")


def run_server(settings: Settings, launch: Launch | None = None) -> int:
    """Bind the API. The database opens when the server starts.

    Returns:
        Zero when the server returns.
    """
    start: Launch = uvicorn.run if launch is None else launch
    application = cast(_Application, import_module("moneta.app"))
    start(
        application.create_app(settings),
        host=settings.bind_host,
        port=_PORT,
        # The application alone reads forwarded headers, so uvicorn must not rewrite the address.
        proxy_headers=False,
        server_header=False,
        # The access log holds the query string, and a search puts statement text there.
        access_log=False,
    )
    return 0


def _say(status: int, reason: str) -> int:
    """Print why a command did not run.

    Returns:
        The exit status.
    """
    print(reason, file=sys.stderr)
    return status
