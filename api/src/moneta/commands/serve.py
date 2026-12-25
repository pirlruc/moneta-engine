"""`serve` refuses a bad configuration or an old database before it listens."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from moneta import entry
from moneta.auth.startup import StartupRefusal, check_runtime
from moneta.commands import CONFIGURATION, REFUSED, USAGE, Refused
from moneta.commands.database import at_head, settings_of
from moneta.models import AppUser
from moneta.settings import Settings, load_settings


def run(args: tuple[str, ...]) -> int:
    """Start the HTTP service.

    Returns:
        Zero after the server returns.

    Raises:
        Refused: An argument was given, the configuration is refused, migrations are pending,
            or there is no user.
    """
    if args:
        raise Refused(USAGE, "serve takes no argument")
    settings = settings_of(load_settings)
    _allow(settings, user_count=1)
    with at_head(settings.database_url) as engine, DbSession(engine) as db:
        users = db.scalar(select(func.count()).select_from(AppUser)) or 0
    _allow(settings, user_count=users)
    return entry.run_server(settings)


def _allow(settings: Settings, *, user_count: int) -> None:
    """Apply the startup refusals.

    Raises:
        Refused: The process must not serve.
    """
    try:
        check_runtime(settings, user_count=user_count)
    except StartupRefusal as refusal:
        status = REFUSED if refusal.code == "no_user" else CONFIGURATION
        raise Refused(status, refusal.code) from None
