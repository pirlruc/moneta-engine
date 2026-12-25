"""A parser the test holds still, and uploads sent from other threads."""

import os
import select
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
    """The parser processes waiting for the test, over two named pipes."""

    def __init__(self, folder: Path) -> None:
        self.parses = 0
        # Every line has a delimiter, or the sniffer does not call it a CSV.
        self.data = f"a;b\n;{folder}".encode()
        for name in ("started", "release"):
            os.mkfifo(folder / name)
        # Read and write, so that opening does not block and a byte stays until the close.
        self.signals = os.open(folder / "started", os.O_RDWR | os.O_NONBLOCK)
        self.gate = os.open(folder / "release", os.O_RDWR | os.O_NONBLOCK)

    def started(self) -> int:
        """Count the parses that have begun."""
        while select.select([self.signals], [], [], 0)[0]:
            self.parses += len(os.read(self.signals, 64))
        return self.parses

    def wait(self, parses: int = 1) -> None:
        """Return once that many parses have begun."""
        deadline = time.monotonic() + 10
        while self.started() < parses:
            left = max(0.0, deadline - time.monotonic())
            assert select.select([self.signals], [], [], left)[0], "the parser did not start"

    def release(self) -> None:
        """Let every parse finish."""
        os.write(self.gate, b"r")

    def close(self) -> None:
        """Release the parsers and close the pipes."""
        self.release()
        os.close(self.signals)
        os.close(self.gate)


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
        held.close()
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
