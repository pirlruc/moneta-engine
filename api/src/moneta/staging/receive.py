"""Read an upload form. The body limit middleware has already bounded its size."""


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
