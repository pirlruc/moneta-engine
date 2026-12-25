"""`migrate-legacy` registers or previews the lines of a legacy workbook."""

from datetime import UTC, datetime

from sqlalchemy.orm import Session as DbSession

from moneta import cli
from moneta.commands.database import at_head, database_settings


def run(args: tuple[str, ...]) -> int:
    """Run the legacy migration on the configured database.

    Returns:
        Zero when the run was stored, 2 for a bad command or file, or 4 for an unknown name.
    """
    url = database_settings().database_url
    with at_head(url) as engine, DbSession(engine) as db:
        return cli.main(("migrate-legacy", *args), db, datetime.now(UTC))
