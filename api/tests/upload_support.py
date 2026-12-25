"""A parser the test holds still, and uploads sent from other threads."""

import time
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

from fastapi.testclient import TestClient

from auth_support import csrf
from moneta_ingest import probe_calls
from moneta_ingest.generic_csv import parse_bankinter_csv
from moneta_ingest.registry import register
from moneta_ingest.sniff import FileKind

Sent = tuple[int, str]


class Held:
    """The parser processes waiting for the test."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        # Every line has a delimiter, or the sniffer does not call it a CSV.
        self.data = f"a;b\n;{folder}".encode()

    def started(self) -> int:
        """Count the parses that have begun."""
        return len(list(self.folder.glob("started-*")))

    def wait(self, parses: int = 1) -> None:
        """Return once that many parses have begun."""
        deadline = time.monotonic() + 10
        while self.started() < parses:
            assert time.monotonic() < deadline, "the parser did not start"
            time.sleep(0.01)

    def release(self) -> None:
        """Let every parse finish."""
        (self.folder / "release").touch()


@contextmanager
def held_parser(folder: Path) -> Iterator[Held]:
    """Replace the CSV parser with one that waits for the test.

    Yields:
        The handle on the waiting parsers.
    """
    register(FileKind.CSV, probe_calls.probe_gated)
    held = Held(folder)
    try:
        yield held
    finally:
        held.release()
        register(FileKind.CSV, parse_bankinter_csv)


def send_file(client: TestClient, account_id: str, data: bytes, name: str = "mov.csv") -> Sent:
    """Upload one file.

    Returns:
        The status code and the response text.
    """
    sent = client.post(
        "/api/v1/imports",
        data={"account_id": account_id},
        files={"file": (name, data, "text/csv")},
        headers=csrf(client),
    )
    return int(sent.status_code), str(sent.text)


def together(client: TestClient, account_id: str, files: list[bytes]) -> list[Future[Sent]]:
    """Start one upload for each file and return without waiting.

    Returns:
        The answers, in the order of the files.
    """
    pool = ThreadPoolExecutor(max_workers=len(files))
    sent = [pool.submit(send_file, client, account_id, data) for data in files]
    pool.shutdown(wait=False)
    return sent
