"""Which address a request comes from. A header counts only through a listed proxy."""

import pytest
from pydantic import TypeAdapter
from starlette.requests import Request

from moneta.auth import client_address as module
from moneta.auth.client_address import client_address, limit_key
from moneta.settings import Settings

_PROXIES = "10.0.0.1, 10.0.0.2,fd00::/8"
_LINE = TypeAdapter(dict[str, str])


@pytest.fixture(autouse=True)
def _warn_again() -> None:
    """The warning is once for each process, so each test starts fresh."""
    module.warn_ignored.cache_clear()


def _request(peer: str | None, *forwarded: str) -> Request:
    """Build a request from one peer with some `X-Forwarded-For` headers."""
    headers = [(b"x-forwarded-for", value.encode()) for value in forwarded]
    client = None if peer is None else (peer, 40000)
    return Request({"type": "http", "headers": headers, "client": client})


def _address(peer: str | None, *forwarded: str, proxies: str = _PROXIES) -> str:
    """Resolve one request against a proxy list."""
    return client_address(_request(peer, *forwarded), Settings(trusted_proxies=proxies))


@pytest.mark.parametrize(
    ("peer", "forwarded", "expected"),
    [
        ("10.0.0.1", ["6.6.6.6, 198.51.100.7"], "198.51.100.7"),
        ("10.0.0.1", ["6.6.6.6", "198.51.100.7"], "198.51.100.7"),
        ("10.0.0.1", ["6.6.6.6, 198.51.100.7, 10.0.0.2"], "198.51.100.7"),
        ("::ffff:10.0.0.1", ["::ffff:198.51.100.7"], "198.51.100.7"),
        ("fd00::1", ["2001:db8::7"], "2001:db8::7"),
        ("10.0.0.1", ["not-an-address, 10.0.0.2"], "10.0.0.2"),
        ("10.0.0.1", ["6.6.6.6, unknown"], "10.0.0.1"),
        ("10.0.0.1", ["10.0.0.2, 10.0.0.1"], "10.0.0.2"),
        ("10.0.0.1", [], "10.0.0.1"),
        ("10.0.0.1", ["6.6.6.6" + ", 10.0.0.2" * 20], "10.0.0.2"),
    ],
)
def test_the_header_is_read_from_the_right(peer: str, forwarded: list[str], expected: str) -> None:
    """Listed proxies are skipped, and the first other address is the client."""
    assert _address(peer, *forwarded) == expected


@pytest.mark.parametrize("proxies", [_PROXIES, ""])
def test_a_header_from_an_unlisted_peer_is_ignored(
    proxies: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """A direct client cannot name its own address. The first attempt is logged once."""
    for _ in range(2):
        assert _address("203.0.113.9", "198.51.100.7", proxies=proxies) == "203.0.113.9"
    [line] = capsys.readouterr().err.splitlines()
    assert _LINE.validate_json(line) == {"event": "forwarded_header_ignored"}


def test_a_request_without_the_header_says_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    """A direct client is its own address, and there is nothing to warn about."""
    assert _address("203.0.113.9") == "203.0.113.9"
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("peer", [None, "testclient"])
def test_a_peer_that_is_no_address_is_unknown(peer: str | None) -> None:
    """The test client and a socket without an address do not raise."""
    assert _address(peer, "198.51.100.7") == "unknown"


@pytest.mark.parametrize(
    ("address", "key"),
    [
        ("198.51.100.7", "198.51.100.7"),
        ("::ffff:198.51.100.7", "198.51.100.7"),
        ("2001:db8:1:2:aaaa::1", "2001:db8:1:2::/64"),
        ("2001:db8:1:2:bbbb::9", "2001:db8:1:2::/64"),
        ("unknown", "unknown"),
    ],
)
def test_the_limit_counts_an_ipv6_network_as_one(address: str, key: str) -> None:
    """One subscriber holds a /64, so its addresses share a key."""
    assert limit_key(address) == key


def test_the_list_takes_addresses_and_networks() -> None:
    """A bare address is one host, and an empty value is no proxy."""
    found = Settings(trusted_proxies="10.0.0.1,fd00::/64").trusted_proxies
    assert [str(network) for network in found] == ["10.0.0.1/32", "fd00::/64"]
    assert Settings(trusted_proxies="").trusted_proxies == ()
    with pytest.raises(ValueError, match="host bits"):
        Settings(trusted_proxies="10.0.0.1/24")
