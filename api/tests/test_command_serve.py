"""`serve`, `worker`, and the legacy commands refuse what they cannot run on."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from auth_support import PHRASE
from command_support import empty_database, fresh_database
from moneta import entry
from moneta.auth.service import create_user
from moneta.entry import main
from moneta.settings import Settings

__all__ = ["empty_database", "fresh_database"]
_SECRET = "s" * 32


@pytest.fixture(name="secrets")
def fixture_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    """Both secrets are set."""
    monkeypatch.setenv("MONETA_SESSION_SECRET", _SECRET)
    monkeypatch.setenv("MONETA_IDENTIFIER_KEY", _SECRET)


@pytest.fixture(name="served")
def fixture_served(monkeypatch: pytest.MonkeyPatch) -> list[Settings]:
    """Record a start of the server without binding a port."""
    seen: list[Settings] = []

    def run(settings: Settings) -> int:
        seen.append(settings)
        return 0

    monkeypatch.setattr(entry, "run_server", run)
    return seen


def test_serve_without_a_secret_returns_3(
    fresh_database: str, served: list[Settings], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A missing secret or an unreadable value is a configuration error."""
    monkeypatch.delenv("MONETA_SESSION_SECRET", raising=False)
    assert main(("serve",)) == 3
    monkeypatch.setenv("MONETA_SESSION_TTL_HOURS", "soon")
    assert main(("serve",)) == 3
    assert served == []


def test_serve_refuses_an_old_schema(
    empty_database: str, secrets: None, served: list[Settings]
) -> None:
    """Nothing listens while migrations are pending."""
    assert main(("serve",)) == 6
    assert served == []


def test_serve_needs_a_user_or_bootstrap(
    fresh_database: str,
    secrets: None,
    served: list[Settings],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An empty household is refused. With a user the server starts."""
    assert main(("serve",)) == 4
    engine = create_engine(fresh_database)
    with Session(engine) as db:
        create_user(db, username="ada", display_name="Ada", password=PHRASE)
    engine.dispose()
    assert main(("serve",)) == 0
    assert [item.database_url for item in served] == [fresh_database]


def test_serve_says_what_to_change_for_a_removed_setting(
    fresh_database: str,
    secrets: None,
    served: list[Settings],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The refusal prints its fixed text, and nothing of the value that was set."""
    monkeypatch.setenv("MONETA_TRUSTED_PROXY", "203.0.113.9")
    assert main(("serve",)) == 3
    said = capsys.readouterr().err
    assert "trusted_proxy_removed. Remove MONETA_TRUSTED_PROXY" in said
    assert "Set MONETA_TRUSTED_PROXIES" in said
    assert "203.0.113.9" not in said
    assert served == []
