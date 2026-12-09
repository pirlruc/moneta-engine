"""Read an upload without keeping more than the size cap."""

from starlette.requests import Request
from starlette.responses import JSONResponse

from moneta.errors import problem

_MARGIN = 65_536


def over_cap(request: Request, cap: int) -> JSONResponse | None:
    """Refuse a declared body that is already over the cap.

    Returns:
        A 413 response, or None when the declared length is acceptable.
    """
    raw = request.headers.get("content-length")
    if raw is not None and raw.isdigit() and int(raw) > cap + _MARGIN:
        return problem(413, "body_too_large", "The body is too large.")
    return None


async def limited_body(request: Request, cap: int) -> bytes | JSONResponse:
    """Read the body, stopping once it passes the cap.

    Returns:
        The bytes, or a 413 response.
    """
    refused = over_cap(request, cap)
    if refused is not None:
        return refused
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > cap + _MARGIN:
            return problem(413, "body_too_large", "The body is too large.")
        body.extend(chunk)
    return bytes(body)


def form_fields(content_type: str, body: bytes) -> dict[str, tuple[str, bytes]] | None:
    """Split a multipart body into named parts.

    Returns:
        Each part's filename and bytes, or None when the body is not multipart.
    """
    marker = _boundary(content_type)
    if marker is None:
        return None
    found: dict[str, tuple[str, bytes]] = {}
    for part in body.split(b"--" + marker):
        item = _part(part)
        if item is not None:
            found[item[0]] = item[1]
    return found


def _boundary(content_type: str) -> bytes | None:
    """Return the multipart boundary.

    Returns:
        The boundary bytes, or None when the header has none.
    """
    marker = "boundary="
    if marker not in content_type:
        return None
    raw = content_type.split(marker, 1)[1].split(";", 1)[0].strip().strip('"')
    if not raw or len(raw) > 70:
        return None
    return raw.encode()


def _part(part: bytes) -> tuple[str, tuple[str, bytes]] | None:
    """Read one multipart part.

    Returns:
        The field name, filename, and bytes, or None for the preamble.
    """
    if b"\r\n\r\n" not in part:
        return None
    header, content = part.split(b"\r\n\r\n", 1)
    name, filename = _disposition(header.decode("latin-1", "replace"))
    if not name:
        return None
    return name, (filename, content.removesuffix(b"\r\n"))


def _disposition(header: str) -> tuple[str, str]:
    """Read the field name and filename.

    Returns:
        The name and the filename. Either may be empty.
    """
    name = ""
    filename = ""
    for piece in header.split(";"):
        item = piece.strip().splitlines()[0].strip()
        if item.startswith("name="):
            name = item.removeprefix("name=").strip('"')
        elif item.startswith("filename="):
            filename = item.removeprefix("filename=").strip('"')
    return name[:80], filename[:200]
