"""The gate counts places and parser slots, and skips the parse for a client that left."""

from typing import cast

import anyio
from fastapi import Request
from starlette.responses import Response

from moneta.routes.upload import parse_in_slot
from moneta.staging.receive import UploadGate


class _Gone:
    """A request whose client has closed the connection."""

    async def is_disconnected(self) -> bool:
        """Report that nobody is listening."""
        return True


def test_a_client_that_left_is_not_parsed_for() -> None:
    """No parser starts, and the slot is free again."""
    gate = UploadGate()

    async def run() -> Response:
        answer = await parse_in_slot(cast(Request, _Gone()), gate, b"\x00")
        assert gate.slots.value == 2
        return cast(Response, answer)

    assert anyio.run(run).status_code == 499


def test_places_run_out_and_come_back() -> None:
    """Four uploads are in the building at most."""
    gate = UploadGate(places=1)
    with gate.place() as first, gate.place() as second:
        assert (first, second) == (True, False)
    assert gate.free == 1
