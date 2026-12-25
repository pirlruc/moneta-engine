"""One upgrade runner at a time, and what the command says when it cannot run."""

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import ProgrammingError

from command_support import empty_database, fresh_database
from moneta import schema
from moneta.advisory_keys import UPGRADE
from moneta.entry import main
from moneta.jobs.stop import Interrupted, Stop

__all__ = ["empty_database", "fresh_database"]


def test_check_and_upgrade(empty_database: str, capsys: pytest.CaptureFixture[str]) -> None:
    """An empty database is pending, the upgrade brings it to head, and a second one is a no-op."""
    assert main(("db", "check")) == 6
    assert main(("db", "upgrade")) == 0
    assert main(("db", "check")) == 0
    assert main(("db", "upgrade")) == 0
    said = capsys.readouterr()
    assert said.err == "migrations_pending\n"
    assert said.out == f"at_head {schema.head()}\n" * 3


def test_an_upgrade_waits_for_the_other_runner(
    empty_database: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """While another holds the lock the runner keeps asking, and goes on when it is free."""
    engine = create_engine(empty_database, isolation_level="AUTOCOMMIT")
    with engine.connect() as other:
        other.scalar(select(func.pg_advisory_lock(UPGRADE)))
        with pytest.raises(schema.UpgradeLocked):
            schema.upgrade(empty_database, Stop(), wait=0.0)
        stopped = Stop()
        stopped.request()
        with pytest.raises(schema.UpgradeLocked):
            schema.upgrade(empty_database, stopped)
        asked: list[float] = []

        def release(_stop: Stop, seconds: float) -> None:
            asked.append(seconds)
            other.scalar(select(func.pg_advisory_unlock(UPGRADE)))

        monkeypatch.setattr(Stop, "wait", release)
        schema.upgrade(empty_database, Stop())
        assert asked == [0.5]
        assert other.scalar(select(func.pg_try_advisory_lock(UPGRADE)))
    engine.dispose()
    assert main(("db", "check")) == 0


def test_a_locked_upgrade_is_reported(empty_database: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The command says that another runner holds the lock."""

    def locked(_url: str, _stop: Stop) -> None:
        raise schema.UpgradeLocked

    def interrupted(_url: str, _stop: Stop) -> None:
        raise Interrupted

    for refusal in (locked, interrupted):
        monkeypatch.setattr(schema, "upgrade", refusal)
        assert main(("db", "upgrade")) == 5


def test_a_database_error_names_no_value(
    empty_database: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The message of a failed statement can hold its values, so only the class is printed."""

    def broken(_url: str, _stop: Stop) -> None:
        raise ProgrammingError("select secret", {"value": "secret"}, Exception("secret"))

    monkeypatch.setattr(schema, "upgrade", broken)
    assert main(("db", "upgrade")) == 1
    assert capsys.readouterr().err == "database_error ProgrammingError\n"
