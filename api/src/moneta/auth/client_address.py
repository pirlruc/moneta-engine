"""The address a request comes from. Rate limits and lockouts use it.

`X-Forwarded-For` is written by whoever sends the request. It counts only when the connection
comes from a listed proxy, and it is read from the right: each proxy appends the address it saw,
so everything left of the first unlisted address is the client's own claim.
"""

from functools import cache
from ipaddress import IPv4Address, IPv6Address, IPv6Network, ip_address

from starlette.requests import Request

from moneta.logging import log
from moneta.settings import Settings

_HOPS = 20
_UNKNOWN = "unknown"

_Address = IPv4Address | IPv6Address


def client_address(request: Request, settings: Settings) -> str:
    """Return the address of the client.

    Returns:
        The connection's address, or the first address that a listed proxy did not add itself.
        `unknown` when the connection has no IP address.
    """
    peer = None if request.client is None else _parse(request.client.host)
    if peer is None:
        return _UNKNOWN
    if not _listed(peer, settings):
        if "x-forwarded-for" in request.headers:
            warn_ignored()
        return str(peer)
    return str(_forwarded(request, peer, settings))


def limit_key(address: str) -> str:
    """Return the key that a limit counts an address under.

    Returns:
        An IPv4 address, the /64 of an IPv6 address, or `unknown`.
    """
    found = _parse(address)
    if found is None:
        return _UNKNOWN
    if isinstance(found, IPv6Address):
        return str(IPv6Network((int(found) >> 64 << 64, 64)))
    return str(found)


@cache
def warn_ignored() -> None:
    """Say once that a peer which is not listed sent the header.

    Behind a proxy that is missing from the list, every client looks like the proxy.
    """
    log("forwarded_header_ignored")


def _forwarded(request: Request, peer: _Address, settings: Settings) -> _Address:
    """Walk the header from the right, past the listed proxies.

    Returns:
        The first address that is not listed. Text that is no address stops the walk, and the
        last address before it stands.
    """
    claimed = ",".join(request.headers.getlist("x-forwarded-for"))
    found = peer
    for text in reversed(claimed.split(",")[-_HOPS:]):
        hop = _parse(text.strip())
        if hop is None:
            break
        found = hop
        if not _listed(hop, settings):
            break
    return found


def _listed(address: _Address, settings: Settings) -> bool:
    """Return whether the address is one of the trusted proxies."""
    return any(address in network for network in settings.trusted_proxies)


def _parse(text: str) -> _Address | None:
    """Read one address. An IPv4 address mapped into IPv6 is that IPv4 address.

    Returns:
        The address, or None when the text is not one.
    """
    try:
        found = ip_address(text)
    except ValueError:
        return None
    if isinstance(found, IPv6Address) and found.ipv4_mapped is not None:
        return found.ipv4_mapped
    return found
