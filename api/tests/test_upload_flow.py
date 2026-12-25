"""An upload is parsed off the event loop, and holds no database connection meanwhile."""

import time
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.pool import Pool

from import_support import _CSV, _household, _object, _session
from moneta.models import ImportBatch
from upload_support import held_parser, send_file, together


def test_health_answers_while_a_file_is_parsed(
    account: tuple[TestClient, str], tmp_path: Path
) -> None:
    """A slow parser does not stop other requests."""
    with _household(account) as (client, _username, created), held_parser(tmp_path) as held:
        [sent] = together(client, created, [held.data])
        held.wait()
        started = time.monotonic()
        assert client.get("/api/v1/health").status_code == 200
        waited = time.monotonic() - started
        held.release()
        assert sent.result()[0] == 201
        assert waited < 1


def test_a_known_file_is_not_parsed_again(account: tuple[TestClient, str], tmp_path: Path) -> None:
    """The second copy is refused from its digest alone."""
    with _household(account) as (client, _username, created), held_parser(tmp_path) as held:
        held.release()
        assert send_file(client, created, held.data)[0] == 201
        assert send_file(client, created, held.data)[0] == 409
        assert held.started() == 1


def test_no_connection_is_held_during_a_parse(
    account: tuple[TestClient, str], tmp_path: Path
) -> None:
    """The pool gets every connection back before the parser runs."""
    out: list[int] = []

    def take(*_args: object) -> None:
        out.append(1)

    def give(*_args: object) -> None:
        out.append(-1)

    with _household(account) as (client, _username, created), held_parser(tmp_path) as held:
        event.listen(Pool, "checkout", take)
        event.listen(Pool, "checkin", give)
        try:
            [sent] = together(client, created, [held.data])
            held.wait()
            holding = sum(out)
            held.release()
            assert sent.result()[0] == 201
        finally:
            event.remove(Pool, "checkout", take)
            event.remove(Pool, "checkin", give)
        assert holding == 0


def test_a_file_name_is_kept_as_sent(account: tuple[TestClient, str]) -> None:
    """Accented letters and a semicolon survive."""
    with _household(account) as (client, _username, created):
        for index, name in enumerate(["extráto.csv", "a;b.csv"]):
            data = _CSV.replace("LOJA TESTE", f"LOJA {index}").encode()
            status, text = send_file(client, created, data, name)
            assert status == 201, text
            assert _stored_name(str(_object(text)["id"])) == name


def _stored_name(batch_id: str) -> str:
    """Read the name the batch kept.

    Returns:
        The name.
    """
    with _session() as db:
        return str(
            db.scalars(select(ImportBatch.file_name).where(ImportBatch.id == batch_id)).one()
        )
