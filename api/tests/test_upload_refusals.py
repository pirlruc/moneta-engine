"""What the upload route refuses, and how it answers when it cannot take more."""

from multiprocessing.context import ForkServerProcess
from tempfile import SpooledTemporaryFile

import anyio
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from auth_support import csrf
from import_support import _CSV, _household, _object, _upload
from moneta.staging.receive import UploadGate
from moneta_ingest.sniff import MAX_UPLOAD_BYTES
from upload_support import send_file

_URL = "/api/v1/imports"
_EDGE = "edge"
_PART = f'--{_EDGE}\r\nContent-Disposition: form-data; name="account_id"\r\n\r\n{{account}}\r\n'
_FILE = (
    f'--{_EDGE}\r\nContent-Disposition: form-data; name="file"; {{name}}\r\n\r\n'
    f"{_CSV}\r\n--{_EDGE}--\r\n"
)


def _raw(client: TestClient, body: str, content_type: str) -> tuple[int, str]:
    """Post a body written by hand.

    Returns:
        The status code and the problem code.
    """
    headers = {**csrf(client), "content-type": content_type}
    sent = client.post(_URL, content=body.encode(), headers=headers)
    return sent.status_code, str(sent.json().get("code"))


def _form(account_id: str, name: str = 'filename="mov.csv"') -> str:
    """Build a complete form body.

    Returns:
        The body.
    """
    return _PART.format(account=account_id) + _FILE.format(name=name)


def _gate(client: TestClient) -> UploadGate:
    """Return the gate of the application behind the client.

    Returns:
        The gate.
    """
    app = client.app
    assert isinstance(app, FastAPI)
    gate = app.state.uploads
    assert isinstance(gate, UploadGate)
    return gate


def test_a_body_that_is_not_the_form_is_refused(account: tuple[TestClient, str]) -> None:
    """A wrong type, a cut body, a bad account, and `filename*` alone are all invalid."""
    with _household(account) as (client, _username, created):
        multipart = f"multipart/form-data; boundary={_EDGE}"
        whole = _form(created)
        bodies = [
            ("{}", "application/json"),
            (whole, "multipart/form-data"),
            (whole, "multipart/form-data; boundary="),
            (whole[:-40], multipart),
            (_form("not-an-id"), multipart),
            (_form("x" * 65), multipart),
            (_form(created, "filename*=UTF-8''mov.csv"), multipart),
            (_PART.format(account=created) + f"--{_EDGE}--\r\n", multipart),
            (_PART.format(account=created) + whole, multipart),
        ]
        for body, content_type in bodies:
            assert _raw(client, body, content_type) == (422, "invalid_body"), body[:200]


def test_control_characters_leave_the_name(account: tuple[TestClient, str]) -> None:
    """A name is stored without characters that are not text."""
    with _household(account) as (client, _username, created):
        body = _form(created, 'filename="a\x01\x7fb.csv"')
        headers = {**csrf(client), "content-type": f"multipart/form-data; boundary={_EDGE}"}
        sent = client.post(_URL, content=body.encode(), headers=headers)
        assert sent.status_code == 201, sent.text
        listed = client.get(_URL).text
        assert '"ab.csv"' in listed


def test_a_file_over_the_limit_is_refused(account: tuple[TestClient, str]) -> None:
    """The file limit holds below the cap of the whole body."""
    with _household(account) as (client, _username, created):
        status, text = _upload(client, created, b"a" * (MAX_UPLOAD_BYTES + 1))
        assert (status, _object(text)["code"]) == (413, "body_too_large")


def test_a_large_file_stays_in_memory(
    account: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A statement of some megabytes is never written to the disk."""
    written: list[int] = []
    monkeypatch.setattr(SpooledTemporaryFile, "rollover", lambda _file: written.append(1))
    with _household(account) as (client, _username, created):
        assert _upload(client, created, b"\x00" * (3 * 1024 * 1024))[0] == 422
    assert not written


def test_an_unknown_account_is_refused_before_the_parse(account: tuple[TestClient, str]) -> None:
    """There is nothing to stage into."""
    with _household(account) as (client, _username, _created):
        status, text = _upload(client, "00000000-0000-0000-0000-000000000000", b"\x00")
        assert (status, _object(text)["code"]) == (422, "scope_required")


def test_a_parser_that_cannot_start_is_not_the_file(
    account: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The answer says to try again later."""

    def refuse(_process: object) -> None:
        raise OSError("no more processes")

    with _household(account) as (client, _username, created):
        monkeypatch.setattr(ForkServerProcess, "start", refuse)
        status, text = _upload(client, created, _CSV.encode())
        assert (status, _object(text)["code"]) == (503, "parser_unavailable")


@pytest.mark.parametrize("full", ["places", "slots"])
def test_a_full_house_answers_busy(account: tuple[TestClient, str], full: str) -> None:
    """With no place or no parser free, the client is told when to come back."""
    with _household(account) as (client, _username, created):
        gate = _gate(client)
        gate.wait_s = 0.01
        if full == "places":
            gate.free = 0
        else:
            gate.slots = anyio.Semaphore(0)
        sent = client.post(
            _URL,
            data={"account_id": created},
            files={"file": ("mov.csv", _CSV.encode())},
            headers=csrf(client),
        )
        assert (sent.status_code, sent.json()["code"]) == (503, "busy")
        assert sent.headers["retry-after"] == "10"


@pytest.mark.parametrize("found", [True, False])
def test_a_constraint_at_the_write_is_a_conflict(
    account: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch, found: bool
) -> None:
    """If a file slips past the checks, the database has the last word."""
    with _household(account) as (client, _username, created):
        first = _object(send_file(client, created, _CSV.encode())[1])["id"]
        answers = [None, None, first if found else None]
        monkeypatch.setattr("moneta.routes.upload.existing_batch", lambda *_: answers.pop(0))
        if not found:

            def clash(*_args: object) -> None:
                raise IntegrityError("insert", {}, Exception())

            monkeypatch.setattr("moneta.routes.upload.stage_file", clash)
        status, text = send_file(client, created, _CSV.encode())
        code = "already_imported" if found else "conflict"
        assert (status, _object(text)["code"]) == (409, code)
