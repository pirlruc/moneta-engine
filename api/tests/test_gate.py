"""Direct checks for the request gate."""

from starlette.requests import Request

from moneta.auth.gate import client_ip, refuse_large


def _request(
    headers: list[tuple[bytes, bytes]],
    *,
    client: tuple[str, int] | None,
) -> Request:
    """Build a request with the headers a gate check reads."""
    return Request({
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "https",
        "path": "/",
        "raw_path": b"/",
        "query_string": b"",
        "headers": headers,
        "client": client,
        "server": ("testserver", 443),
    })


def test_a_trusted_proxy_uses_the_forwarded_address() -> None:
    """The first forwarded hop is the client when the proxy is trusted."""
    request = _request(
        [(b"x-forwarded-for", b"198.51.100.10, 10.0.0.1")],
        client=("203.0.113.8", 1234),
    )
    assert client_ip(request, trusted_proxy=True) == "198.51.100.10"
    assert client_ip(request, trusted_proxy=False) == "203.0.113.8"
    direct = _request([], client=("203.0.113.8", 1234))
    assert client_ip(direct, trusted_proxy=True) == "203.0.113.8"


def test_a_missing_client_is_unknown() -> None:
    """A request without an address does not raise."""
    request = _request([], client=None)
    assert client_ip(request, trusted_proxy=False) == "unknown"


def test_a_body_over_one_megabyte_is_refused() -> None:
    """The gate reads Content-Length and does not parse the body."""
    request = _request([(b"content-length", b"1000001")], client=("127.0.0.1", 9))
    refused = refuse_large(request)
    assert refused is not None
    assert refused.status_code == 413
    assert refuse_large(_request([], client=("127.0.0.1", 9))) is None
